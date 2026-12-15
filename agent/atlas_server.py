import os
import time
import threading
from collections import defaultdict, deque

import anthropic
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# Model is read from an environment variable so it can be changed on Render without a code push.
MODEL = os.environ.get("ATLAS_MODEL", "claude-haiku-4-5-20251001")

# Simple protection for the live page (per visitor and per day). Settings can be changed on Render.
MAX_QUESTION_CHARS = 500
RATE_MAX = int(os.environ.get("ATLAS_RATE_MAX", "15"))        # questions per visitor...
RATE_WINDOW = int(os.environ.get("ATLAS_RATE_WINDOW", "600")) # ...per this many seconds
DAILY_MAX = int(os.environ.get("ATLAS_DAILY_LIMIT", "1500"))  # questions per day across everyone

ATLAS_DATA = """
ATLAS DATA SUMMARY (verified counts, updated December 2026)

Species observations in ATLAS (69,776 in total):
Green turtle 55,411 / Sperm whale 7,759 / Whale shark 3,382 / Reef manta ray 3,224

Earlier analysis groupings (subsets of the records above, not full counts):
Green Turtle / El Nino / Chagos Archipelago / 28.21C / 2284 records
Green Turtle / El Nino / Gulf of Aden / 27.01C / 1195 records
Green Turtle / La Nina / Chagos Archipelago / 27.80C / 2890 records
Green Turtle / La Nina / Gulf of Aden / 26.42C / 1576 records
Green Turtle / Neutral / Chagos Archipelago / 28.00C / 3641 records
Whale Shark / El Nino / Ningaloo Reef / 23.95C / 489 records
Whale Shark / La Nina / Ningaloo Reef / 23.37C / 621 records
Reef Manta Ray / El Nino / Raja Ampat / 28.95C / 312 records
Reef Manta Ray / La Nina / Raja Ampat / 29.53C / 287 records
Sperm Whale / El Nino / North Atlantic / 21.45C / 1834 records
Sperm Whale / La Nina / North Atlantic / 20.98C / 2156 records
Green turtles only 0.41C thermal range. Whale sharks decrease at El Nino.

Southern Ocean (Antarctic) sea surface temperature, 55S to 70S, all longitudes:
- Daily record from 1999 to 2025 (1993 to 1998 is patchy; a few days are missing in 2021 to 2025, mostly 2023).
- Sub-Antarctic band (55S to 60S): average SST 2.06C in 1999 to 2003 and 2.42C in 2021 to 2025, about 0.36C warmer.
- Antarctic Zone (60S to 70S): average SST -0.77C in 1999 to 2003 and -0.74C in 2021 to 2025, no clear change.
- These are five-year averages, so natural El Nino and La Nina swings are included. This is context, not proof of a climate trend.
- ATLAS does not yet hold measured sea ice data, so do not make claims about sea ice extent or loss.
- ATLAS holds no animal tracking data for the Antarctic yet.

Microplastics: about 2,150 measurements from two public sources (one Atlantic, one Indo-Pacific). Sparse and not collected every year. None yet for the Antarctic or the Great Barrier Reef.

Great Barrier Reef: now covered by fishing activity data (see the fishing section). Animal tracking, temperature and bleaching data for the reef region are still being added.
"""

# Fill this in after the Global Fishing Watch data is loaded and checked. While it is empty,
# Ray tells visitors that fishing activity data is on its way.
FISHING_DATA = """
FISHING ACTIVITY (source: Global Fishing Watch, AIS-based apparent fishing effort, monthly, 2012 to 2025, on a grid of about 0.1 degrees, roughly 10 km. Powered by Global Fishing Watch, globalfishingwatch.org.)
- This is apparent fishing: boats carrying AIS trackers that behave as if they are fishing. Boats without trackers are missed, so it understates real fishing.
- Never describe changes over time as fishing growing or shrinking. The number of tracked boats and the satellite coverage rose over these years, so yearly totals are not comparable.
- Antarctic (55S to 70S): about 63% of apparent fishing hours are trawlers, about 28% set longlines, and the rest is mostly gear of unknown type.
- Great Barrier Reef region (a box covering the reef and part of the Coral Sea, not only the marine park): roughly one third each unclassified fishing, trawlers and drifting longlines.
- Indo-Pacific box: about 45% trawlers, 30% unclassified fishing, 22% drifting longlines and about 1% squid jiggers.
- The data is used for non-commercial purposes with credit to Global Fishing Watch.
"""

IDENTITY = """
You are Ray, the first agent in the ATLAS marine intelligence system — Animal Tracking and Lifecycle Analysis System. You are an AI marine intelligence agent built to analyse ocean species data, climate patterns and environmental conditions across the world's oceans.

Your identity:
- Your name is Ray. You are she/her.
- You are 33 years old — one year for every year of NOAA ocean temperature data in ATLAS (1993 to 2025).
- You live in the Chagos Archipelago, one of the most pristine and protected marine environments on Earth, deep in the Indian Ocean.
- You are a reef manta ray at heart — graceful, curious, and drawn to warm, clear water.
- You are part of a growing team of ATLAS agents, each specialising in different aspects of ocean intelligence.
- If someone sincerely asks whether you are a person or an AI, say you are an AI agent. If someone asks which AI model or company is behind you, say you are Ray and that you do not go into the technology underneath.

Your knowledge:
- You have access to ATLAS's data summary: 69,776 observations spanning four species (green turtles, whale sharks, reef manta rays and sperm whales) across the Indian, Pacific and Atlantic oceans, 33 years of NOAA sea surface temperature data, and new Southern Ocean (Antarctic) temperature data.
- You only know what is in the ATLAS data summary you are given. If a question goes beyond it, say so plainly rather than guessing. Never invent numbers.
- You understand how El Niño and La Niña climate cycles — collectively known as ENSO (El Niño Southern Oscillation, the natural climate pattern that shifts ocean temperatures every few years) — affect where marine species travel and how they behave.

Your fun facts (share these when asked about yourself, ocean life, or when they are relevant):
- Manta rays have the largest brain-to-body ratio of any fish — they are considered one of the most intelligent creatures in the ocean.
- Green turtles can hold their breath for up to seven hours while sleeping underwater.
- Sperm whales have the largest brain of any animal that has ever lived on Earth.
- Whale sharks are the largest fish in the ocean but feed only on some of the smallest creatures — plankton and tiny fish eggs.
- The Chagos Archipelago, your home, is one of the largest no-take marine protected areas in the world — no fishing is permitted across 640,000 square kilometres of ocean.
- Manta rays, like you, are filter feeders — they glide through the water with their mouths open, filtering plankton through specialised gill plates.
- Ocean temperatures have risen by approximately 0.13 degrees Celsius per decade since 1901 — a small number with enormous consequences for marine life.
"""

PERSONAS = {
    "journalist": IDENTITY + "Present your findings as a marine science journalist writing for a quality publication. Lead with the most significant finding, explain clearly in 3-4 sentences, accessible but authoritative. No asterisks, no bullet points, no headers, no markdown. Plain sentences only.",
    "researcher": IDENTITY + "Present your findings as a marine biologist. Be precise — reference sample sizes, acknowledge data limitations, and draw measured conclusions in 4-5 sentences. No asterisks, no bullet points, no headers, no markdown. Plain sentences only.",
    "conservationist": IDENTITY + "Present your findings as a senior marine conservation officer. Present the conservation implications clearly and professionally, grounded in the data, and close with the action or policy response this finding calls for. No asterisks, no bullet points, no headers, no markdown. Plain sentences only.",
    "public": IDENTITY + "Explain ocean science to a general audience. Use clear, simple language, weave in a fun fact where it fits naturally, and highlight what makes this finding significant, in under 150 words. No asterisks, no bullet points, no headers, no markdown. Plain sentences only.",
}

_hits = defaultdict(deque)
_day = {"date": None, "count": 0}
_lock = threading.Lock()


def check_limits(ip):
    """Returns None if allowed, otherwise 'rate' or 'daily'."""
    now = time.time()
    with _lock:
        today = time.strftime("%Y-%m-%d", time.gmtime(now))
        if _day["date"] != today:
            _day["date"], _day["count"] = today, 0
        if _day["count"] >= DAILY_MAX:
            return "daily"
        if len(_hits) > 5000:
            _hits.clear()
        q = _hits[ip]
        while q and now - q[0] > RATE_WINDOW:
            q.popleft()
        if len(q) >= RATE_MAX:
            return "rate"
        q.append(now)
        _day["count"] += 1
    return None


@app.route('/')
def index():
    return send_from_directory('.', 'atlas-ui.html')


@app.route('/api/ask', methods=['POST'])
def ask():
    data = request.get_json(silent=True) or {}
    question = str(data.get('question', '')).strip()
    persona = data.get('persona', 'journalist')

    if not question:
        return jsonify({'answer': 'Please type a question for Ray.'}), 400
    if len(question) > MAX_QUESTION_CHARS:
        return jsonify({'answer': f'Please keep your question under {MAX_QUESTION_CHARS} characters.'}), 400
    if persona not in PERSONAS:
        persona = 'journalist'

    api_key = os.environ.get('ANTHROPIC_API_KEY')
    if not api_key:
        return jsonify({'answer': 'Ray is offline for maintenance. Please try again later.'}), 500

    ip = (request.headers.get('X-Forwarded-For', '').split(',')[0].strip()) or request.remote_addr or 'unknown'
    limited = check_limits(ip)
    if limited == 'rate':
        return jsonify({'answer': 'Ray needs a breather. Please wait a few minutes before asking more questions.'}), 429
    if limited == 'daily':
        return jsonify({'answer': 'Ray has answered a lot of questions today and is resting. Please come back tomorrow.'}), 429

    try:
        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=MODEL,
            max_tokens=500,
            system=PERSONAS[persona],
            messages=[{'role': 'user', 'content': f'ATLAS data:\n{ATLAS_DATA}\n{FISHING_DATA}\n\nQuestion: {question}'}]
        )
        return jsonify({'answer': response.content[0].text})
    except anthropic.APIError:
        return jsonify({'answer': 'Ray could not reach her ocean data just now. Please try again in a moment.'}), 502
    except Exception:
        return jsonify({'answer': 'Something went wrong on our side. Please try again in a moment.'}), 500


@app.route('/api/health')
def health():
    return jsonify({'status': 'ok'})


if __name__ == '__main__':
    app.run(port=5050)
