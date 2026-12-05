"""Curated preset question banks and room-start generator for Education Mode."""

from __future__ import annotations

import http.client
import json
import os
import random
from typing import Any

PRESET_BANKS: dict[str, list[dict[str, Any]]] = {
    "Networking": [
        {
            "q": "Which protocol maps a domain name to an IP address?",
            "c": "Listens on port 53.",
            "o": ["DNS", "DHCP", "ARP", "FTP"],
            "a": 0,
            "exp": "DNS (Domain Name System) resolves human-readable domain names to IP addresses on port 53.",
        },
        {
            "q": "Which OSI layer is responsible for IP routing across networks?",
            "c": "Layer 3 — sits between Data Link and Transport.",
            "o": ["Physical", "Network", "Session", "Application"],
            "a": 1,
            "exp": "The Network layer (Layer 3) handles logical addressing and routing via IP.",
        },
        {
            "q": "Which protocol dynamically assigns IP addresses to devices on a LAN?",
            "c": "Uses Discover, Offer, Request, Acknowledge (DORA).",
            "o": ["SMTP", "SNMP", "DHCP", "ICMP"],
            "a": 2,
            "exp": "DHCP automatically leases IP addresses and gateway configuration using the DORA handshake.",
        },
        {
            "q": "Which transport protocol guarantees ordered, reliable delivery?",
            "c": "Uses a 3-way handshake (SYN, SYN-ACK, ACK).",
            "o": ["UDP", "TCP", "ICMP", "ARP"],
            "a": 1,
            "exp": "TCP provides reliable, ordered byte-stream delivery with acknowledgments and retransmissions.",
        },
        {
            "q": "Which protocol translates an IPv4 address into a local MAC address?",
            "c": "Broadcasts a 'Who has...' request on the local segment.",
            "o": ["ARP", "BGP", "NAT", "SSH"],
            "a": 0,
            "exp": "ARP (Address Resolution Protocol) resolves Layer 3 IPv4 addresses to Layer 2 MAC addresses.",
        },
        {
            "q": "What is the default port for HTTPS traffic?",
            "c": "400 + 43.",
            "o": ["80", "22", "443", "8080"],
            "a": 2,
            "exp": "HTTPS uses TLS over TCP port 443 by default.",
        },
        {
            "q": "Which utility uses ICMP Echo Request/Reply to test host reachability?",
            "c": "Named after sonar pulses.",
            "o": ["traceroute", "ping", "netstat", "dig"],
            "a": 1,
            "exp": "ping sends ICMP Echo Request packets and measures round-trip time from Echo Replies.",
        },
    ],
    "Cybersecurity": [
        {
            "q": "Which attack tricks a user into handing over credentials via a fake message?",
            "c": "The name comes from fishing.",
            "o": ["Phishing", "DDoS", "SQL injection", "Ransomware"],
            "a": 0,
            "exp": "Phishing uses deceptive emails or links to steal credentials or sensitive data.",
        },
        {
            "q": "Which vulnerability lets an attacker alter a database query through unescaped input?",
            "c": "Often tested with `' OR 1=1 --`.",
            "o": ["XSS", "CSRF", "SQL injection", "Clickjacking"],
            "a": 2,
            "exp": "SQL injection occurs when untrusted input is concatenated directly into SQL queries.",
        },
        {
            "q": "Which HTTP security header restricts where scripts and styles can load from?",
            "c": "Abbreviated CSP.",
            "o": [
                "Content-Security-Policy",
                "Strict-Transport-Security",
                "X-Content-Type-Options",
                "Referrer-Policy",
            ],
            "a": 0,
            "exp": "Content-Security-Policy (CSP) mitigates XSS by whitelisting allowed script and resource origins.",
        },
        {
            "q": "Which cryptographic property ensures a message was not altered in transit?",
            "c": "One of the three pillars of CIA (not Confidentiality or Availability).",
            "o": ["Confidentiality", "Integrity", "Availability", "Non-repudiation"],
            "a": 1,
            "exp": "Integrity guarantees that data has not been tampered with, typically verified via hashes or MACs.",
        },
        {
            "q": "Which technique mitigates Cross-Site Request Forgery (CSRF) on state-changing forms?",
            "c": "A secret per-session or per-request token verified on POST.",
            "o": ["Base64 encoding", "CSRF token", "Gzip compression", "DNS caching"],
            "a": 1,
            "exp": "An unpredictable CSRF token ensures the request originated from the legitimate site's form.",
        },
        {
            "q": "Why should passwords be stored with a unique per-user salt before hashing?",
            "c": "Defeats precomputed rainbow tables.",
            "o": [
                "To make hashes shorter",
                "To prevent rainbow table & duplicate hash attacks",
                "To allow decrypting the password later",
                "To speed up network transfer",
            ],
            "a": 1,
            "exp": "Unique salts ensure identical passwords produce different hashes and defeat precomputed rainbow tables.",
        },
        {
            "q": "Which principle grants a user or process only the minimum permissions needed?",
            "c": "Known as PoLP.",
            "o": [
                "Security by obscurity",
                "Least privilege",
                "Open design",
                "Defense in depth",
            ],
            "a": 1,
            "exp": "The Principle of Least Privilege limits damage if an account or service is compromised.",
        },
    ],
    "Python": [
        {
            "q": "Which keyword defines a function in Python?",
            "c": "It comes before the function name and the line ends with a colon.",
            "o": ["def", "class", "import", "return"],
            "a": 0,
            "exp": "`def` introduces a function definition in Python.",
        },
        {
            "q": "Which built-in data structure stores unique, unordered elements?",
            "c": "Written with curly braces `{1, 2, 3}` without colons.",
            "o": ["list", "tuple", "set", "dict"],
            "a": 2,
            "exp": "A `set` automatically deduplicates elements and supports O(1) average membership checks.",
        },
        {
            "q": "Which statement ensures a file or lock is cleaned up even if an exception occurs?",
            "c": "Uses a context manager.",
            "o": ["with", "yield", "lambda", "pass"],
            "a": 0,
            "exp": "The `with` statement invokes `__enter__` and `__exit__` to guarantee resource cleanup.",
        },
        {
            "q": "What does `[x * 2 for x in range(3)]` evaluate to?",
            "c": "Starts at 0 and has 3 elements.",
            "o": ["[0, 2, 4]", "[2, 4, 6]", "[0, 1, 2]", "[1, 2, 3]"],
            "a": 0,
            "exp": "`range(3)` yields 0, 1, 2; doubling each gives `[0, 2, 4]`.",
        },
        {
            "q": "Which immutable sequence type uses parentheses `(1, 2, 3)`?",
            "c": "Cannot be modified in-place after creation.",
            "o": ["list", "tuple", "dict", "bytearray"],
            "a": 1,
            "exp": "Tuples are immutable ordered sequences.",
        },
        {
            "q": "Which keyword pauses a generator function and returns a value to the caller?",
            "c": "Unlike `return`, execution resumes on the next `next()` call.",
            "o": ["break", "continue", "yield", "raise"],
            "a": 2,
            "exp": "`yield` turns a function into a lazy generator.",
        },
        {
            "q": "Which dictionary method returns a default value instead of raising KeyError?",
            "c": "Three-letter method name: `d.___(key, default)`.",
            "o": ["pop", "get", "keys", "items"],
            "a": 1,
            "exp": "`dict.get(key, default)` safely returns `default` when `key` is absent.",
        },
    ],
    "Biology": [
        {
            "q": "Which organelle produces most of a cell\u2019s ATP?",
            "c": "Often called the powerhouse of the cell.",
            "o": ["Mitochondria", "Ribosome", "Nucleus", "Golgi body"],
            "a": 0,
            "exp": "Mitochondria carry out oxidative phosphorylation to generate ATP.",
        },
        {
            "q": "Which molecule carries genetic instructions in most living organisms?",
            "c": "Double-stranded helix with A, T, C, G bases.",
            "o": ["DNA", "Glucose", "Lipid", "Keratin"],
            "a": 0,
            "exp": "DNA stores hereditary information in complementary base pairs.",
        },
        {
            "q": "Which organelle synthesizes proteins by translating mRNA?",
            "c": "Made of rRNA and proteins; docks on rough ER.",
            "o": ["Lysosome", "Ribosome", "Vacuole", "Centriole"],
            "a": 1,
            "exp": "Ribosomes decode mRNA codons into polypeptide chains.",
        },
        {
            "q": "During photosynthesis, which gas do plants absorb from the atmosphere?",
            "c": "Formula: CO2.",
            "o": ["Oxygen", "Nitrogen", "Carbon dioxide", "Methane"],
            "a": 2,
            "exp": "Plants fix carbon dioxide into sugars using light energy and water.",
        },
        {
            "q": "What is the movement of water across a semipermeable membrane called?",
            "c": "A special case of diffusion for water.",
            "o": ["Osmosis", "Mitosis", "Endocytosis", "Transcription"],
            "a": 0,
            "exp": "Osmosis moves water from lower solute concentration to higher solute concentration.",
        },
        {
            "q": "Which type of cell division produces two genetically identical daughter cells?",
            "c": "Used for growth and tissue repair (not meiosis).",
            "o": ["Meiosis", "Mitosis", "Fermentation", "Glycolysis"],
            "a": 1,
            "exp": "Mitosis preserves chromosome number to produce identical somatic cells.",
        },
        {
            "q": "Which blood cells carry oxygen from the lungs to tissues?",
            "c": "Contain hemoglobin and lack a nucleus in mature mammals.",
            "o": ["White blood cells", "Platelets", "Red blood cells", "Plasma cells"],
            "a": 2,
            "exp": "Red blood cells (erythrocytes) bind oxygen via hemoglobin.",
        },
    ],
    "History": [
        {
            "q": "In which year did World War II end?",
            "c": "The war in Europe ended in the spring of this year.",
            "o": ["1943", "1945", "1947", "1950"],
            "a": 1,
            "exp": "World War II ended in 1945 (May in Europe, September in the Pacific).",
        },
        {
            "q": "Which ancient civilization built Machu Picchu in the Andes?",
            "c": "Centered in Cusco, Peru.",
            "o": ["Maya", "Aztec", "Inca", "Olmec"],
            "a": 2,
            "exp": "Machu Picchu was built by the Inca Empire in the 15th century.",
        },
        {
            "q": "Which invention by Johannes Gutenberg revolutionized European literacy in the 1440s?",
            "c": "Used movable metal type.",
            "o": ["Steam engine", "Printing press", "Compass", "Telescope"],
            "a": 1,
            "exp": "Gutenberg's movable-type printing press dramatically accelerated the spread of books and ideas.",
        },
        {
            "q": "Which trade network connected China with the Mediterranean world for centuries?",
            "c": "Named after a prized Chinese textile.",
            "o": ["Amber Road", "Silk Road", "Spice Route", "Trans-Saharan Trail"],
            "a": 1,
            "exp": "The Silk Road linked East Asia, Central Asia, Persia, and the Mediterranean.",
        },
        {
            "q": "In which year did humans first land on the Moon during Apollo 11?",
            "c": "One year before 1970.",
            "o": ["1965", "1967", "1969", "1972"],
            "a": 2,
            "exp": "Apollo 11 landed on the Moon on July 20, 1969.",
        },
        {
            "q": "Which 1215 English charter limited the monarch's power under law?",
            "c": "Latin for 'Great Charter'.",
            "o": ["Bill of Rights", "Magna Carta", "Treaty of Verdun", "Domesday Book"],
            "a": 1,
            "exp": "King John sealed the Magna Carta in 1215 at Runnymede.",
        },
        {
            "q": "Which wall fell in November 1989, symbolizing the end of the Cold War?",
            "c": "Divided a German capital city.",
            "o": ["Hadrian's Wall", "Berlin Wall", "Great Wall", "Antonine Wall"],
            "a": 1,
            "exp": "The fall of the Berlin Wall on November 9, 1989 paved the way for German reunification.",
        },
    ],
}


def _try_gemini_questions(topic: str, rounds: int) -> list[dict[str, Any]] | None:
    """Optionally generate custom-topic questions via Gemini REST API when GEMINI_API_KEY is set."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    prompt = (
        f"Generate exactly {rounds} multiple-choice quiz questions about '{topic}'. "
        "Return ONLY valid JSON array of objects with keys: "
        '"q" (question string), "c" (short 1-sentence clue without giving away the exact option word), '
        '"o" (array of 4 short strings), "a" (integer 0-3), "exp" (1-sentence explanation).'
    )
    path = f"/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    try:
        conn = http.client.HTTPSConnection("generativelanguage.googleapis.com", timeout=6.0)
        conn.request("POST", path, body=body, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        if resp.status != 200:
            return None
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        start = text.find("[")
        end = text.rfind("]") + 1
        if start < 0 or end <= start:
            return None
        parsed = json.loads(text[start:end])
        if not isinstance(parsed, list) or len(parsed) < rounds:
            return None
        cleaned: list[dict[str, Any]] = []
        for item in parsed[:rounds]:
            if (
                isinstance(item, dict)
                and isinstance(item.get("q"), str)
                and isinstance(item.get("c"), str)
                and isinstance(item.get("o"), list)
                and len(item["o"]) == 4
                and isinstance(item.get("a"), int)
                and 0 <= item["a"] <= 3
            ):
                cleaned.append(
                    {
                        "q": item["q"].strip(),
                        "c": item["c"].strip(),
                        "o": [str(opt).strip() for opt in item["o"]],
                        "a": item["a"],
                        "exp": str(item.get("exp") or "").strip(),
                    }
                )
        return cleaned if len(cleaned) == rounds else None
    except Exception:
        return None


def _fallback_custom_questions(topic: str, rounds: int, rng: random.Random) -> list[dict[str, Any]]:
    """Deterministic offline fallback when no AI key is configured."""
    templates = [
        (
            f"In {topic}, which stage comes first in a systematic investigation?",
            "Starts with observing the baseline before changing variables.",
            [
                "Observation & baseline check",
                "Random trial without logging",
                "Skipping verification",
                "Deleting all records",
            ],
            0,
            f"Systematic work in {topic} always begins with a baseline observation.",
        ),
        (
            f"When collaborating on a {topic} problem under HalfTruth rules, what must stay private?",
            "Nobody is allowed to show their screen to teammates.",
            [
                "Each role's private screen",
                "Verbal communication",
                "The countdown timer",
                "The room code",
            ],
            0,
            "Asymmetric teamwork requires verbalizing clues without screen-sharing.",
        ),
        (
            f"In {topic}, what is the safest way to validate a hypothesis before acting?",
            "Compare two independent sources of evidence.",
            [
                "Cross-check clue and rulebook",
                "Guess immediately",
                "Ignore contradictory data",
                "Repeat the same failed step",
            ],
            0,
            f"Cross-checking independent clues prevents costly mistakes in {topic}.",
        ),
        (
            f"Which habit best prevents errors when applying {topic} under time pressure?",
            "Confirming the exact target before executing.",
            [
                "Verify target and state aloud",
                "Act before teammates finish speaking",
                "Skip reading constraints",
                "Mute all teammates",
            ],
            0,
            "Verifying constraints aloud eliminates miscommunication strikes.",
        ),
        (
            f"In {topic}, why are deterministic logs valuable after a session?",
            "They let anyone replay and verify every step.",
            [
                "Auditing & deterministic replay",
                "Hiding mistakes permanently",
                "Disabling error checks",
                "Slowing down execution",
            ],
            0,
            "Deterministic logs allow exact replay and root-cause analysis.",
        ),
        (
            f"When two facts in {topic} seem to conflict, what should a team do?",
            "Re-check the source conditions before choosing.",
            [
                "Re-verify source conditions",
                "Pick an option at random",
                "Ignore the discrepancy",
                "End the mission early",
            ],
            0,
            "Re-verifying source conditions resolves apparent contradictions.",
        ),
        (
            f"What makes a {topic} solution reproducible?",
            "Using the same inputs and documented rules.",
            [
                "Same inputs and explicit rules",
                "Undocumented guesswork",
                "Changing rules mid-run",
                "Skipping validation",
            ],
            0,
            "Reproducibility depends on explicit rules and recorded initial inputs.",
        ),
    ]
    picked = templates[:rounds]
    out: list[dict[str, Any]] = []
    for q, c, opts, ans_idx, exp in picked:
        indexed = list(enumerate(opts))
        rng.shuffle(indexed)
        new_opts = [text for _, text in indexed]
        new_ans = next(i for i, (orig_i, _) in enumerate(indexed) if orig_i == ans_idx)
        out.append({"q": q, "c": c, "o": new_opts, "a": new_ans, "exp": exp})
    return out


def generate_questions(
    topic: str,
    rounds: int,
    seed: int,
) -> list[dict[str, Any]]:
    """Return `rounds` questions for `topic` (curated bank if preset, else AI/fallback)."""
    clean_rounds = rounds if rounds in (3, 5, 7) else 5
    rng = random.Random(seed)  # noqa: S311
    if topic in PRESET_BANKS:
        pool = list(PRESET_BANKS[topic])
        rng.shuffle(pool)
        return [dict(item) for item in pool[:clean_rounds]]

    ai_questions = _try_gemini_questions(topic, clean_rounds)
    if ai_questions is not None:
        return ai_questions
    return _fallback_custom_questions(topic, clean_rounds, rng)


def build_quiz_pstate(mission: dict[str, Any], seed: int) -> dict[str, Any]:
    """Build initial `puzzles['quiz']` state saved into `initial_state` at game start."""
    topic = str(mission.get("topic") or "Networking").strip()[:40] or "Networking"
    try:
        rounds = int(mission.get("rounds", 5))
    except (TypeError, ValueError):
        rounds = 5
    if rounds not in (3, 5, 7):
        rounds = 5
    questions = generate_questions(topic, rounds, seed)
    return {
        "status": "pending",
        "topic": topic,
        "rounds": rounds,
        "current_round": 0,
        "correct_count": 0,
        "history": [],
        "public": {
            "topic": topic,
            "rounds": rounds,
        },
        "secrets": {
            "questions": questions,
        },
    }
