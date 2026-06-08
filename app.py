"""Flask entry point: routes, SSE stream, job lifecycle, background thread dispatch."""

from __future__ import annotations

import json
import queue
import threading
import uuid

import yaml
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request, send_file, send_from_directory

load_dotenv()  # reads .env into os.environ before brain._detect_mode() ever runs

from modules import storage

# ─── App setup ────────────────────────────────────────────────────────────────

app = Flask(__name__)
storage.init_db()

# Active job queues: job_id → Queue[dict].  Cleaned up ~5 min after job finishes.
_queues: dict[str, queue.Queue] = {}
# Per-job stop signals: job_id → threading.Event.  Set via POST /api/jobs/<id>/stop.
_stop_events: dict[str, threading.Event] = {}
_queues_lock = threading.Lock()


# ─── Config ───────────────────────────────────────────────────────────────────

def _cfg() -> dict:
    try:
        with open("config.yaml") as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {}


# ─── Background job runner ────────────────────────────────────────────────────

def _score_and_pitch(
    business_id: int,
    business: dict,
    feedback_history: list,
) -> tuple:
    """Run in a thread-pool worker. Returns (score_dict, pitch_str, tier_str)."""
    from modules import brain
    score_result = brain.score_lead(business, feedback_history)
    pitch_text   = brain.pitch_angle(business)
    tier         = brain.outreach_tier(business)
    return score_result, pitch_text, tier


def _run_job(
    job_id: str,
    niche: str,
    city: str,
    cap: int | None,
    cfg: dict,
    stop_event: threading.Event,
) -> None:
    # Late imports keep startup fast and errors visible at job-start time
    from concurrent.futures import ThreadPoolExecutor, as_completed

    from modules import brain
    from modules.classifier import classify_and_update
    from modules.scraper import run as scrape

    q = _queues.get(job_id)

    def emit(evt: dict) -> None:
        if q is not None:
            q.put(evt)

    def _stopped() -> bool:
        return stop_event.is_set()

    try:
        storage.update_job_status(job_id, "running")

        # ── Stage 1: Scrape (rolling 24h cap) ─────────────────────────────────
        global_cap  = cfg.get("limits", {}).get("daily_cap", 150)
        used_today  = storage.get_scraped_count_last_24h()
        remaining   = max(0, global_cap - used_today)

        if remaining == 0:
            storage.update_job_status(job_id, "done", finished=True)
            emit({"type": "error",
                  "message": f"Daily cap of {global_cap} leads reached. Try again later."})
            return

        # Per-job cap overrides the rolling budget only if it's lower
        effective_cap = min(remaining, cap) if cap else remaining
        cfg.setdefault("limits", {})["daily_cap"] = effective_cap
        print(
            f"[cap] daily_cap={global_cap}, used_24h={used_today}, "
            f"allowed_this_job={effective_cap}"
        )

        scraped = scrape(
            job_id, niche, city,
            progress_queue=q,
            cfg=cfg,
            stop_event=stop_event,
        )
        n_scraped = len(scraped)

        # ── Handle stop that occurred during scraping ──────────────────────────
        if _stopped():
            storage.update_job_status(job_id, "stopped", finished=True)
            # Scraper already emitted {"type": "stopped"} to q — don't emit again
            return

        if n_scraped == 0:
            storage.update_job_status(job_id, "done", finished=True)
            emit({"type": "done", "total": 0, "duplicates": 0,
                  "has_website": 0, "no_website": 0})
            return

        # ── Stage 2: Classify (sets website_status + has_website) ─────────────
        if _stopped():
            storage.update_job_status(job_id, "stopped", finished=True)
            emit({"type": "stopped", "total": n_scraped})
            return

        emit({"type": "progress", "stage": "classifying",
              "message": "Classifying results…"})
        has_website, no_website = classify_and_update(job_id)

        # ── Stage 3: Score (fast, no per-site enrichment) ─────────────────────
        if _stopped():
            storage.update_job_status(job_id, "stopped", finished=True)
            emit({"type": "stopped", "total": n_scraped})
            return

        all_db = has_website + no_website
        if all_db:
            emit({"type": "progress", "stage": "scoring",
                  "message": f"Scoring {len(all_db)} leads…"})

            feedback_history = brain.get_feedback_history(20)
            max_workers = 2 if brain._MODE == "LOCAL" else 4
            score_executor = ThreadPoolExecutor(max_workers=max_workers)
            score_futures: dict = {}

            for biz in all_db:
                bid = biz.get("id")
                if bid:
                    fut = score_executor.submit(
                        _score_and_pitch, bid, dict(biz), feedback_history
                    )
                    score_futures[fut] = bid

            for fut in as_completed(score_futures):
                if _stopped():
                    break
                bid = score_futures[fut]
                try:
                    score_result, pitch_text, tier = fut.result()
                    storage.save_score(bid, score_result["score"], score_result["reason"], tier)
                    storage.save_pitch(bid, pitch_text)
                    emit({
                        "type":    "score_update",
                        "lead_id": bid,
                        "score":   score_result["score"],
                        "reason":  score_result["reason"],
                        "pitch":   pitch_text,
                    })
                except Exception:
                    pass  # this lead stays unscored; never block the job

            score_executor.shutdown(wait=False)

        if _stopped():
            storage.update_job_status(job_id, "stopped", finished=True)
            emit({"type": "stopped", "total": n_scraped})
            return

        # ── Done ───────────────────────────────────────────────────────────────
        n_db = len(storage.get_businesses(job_id))
        dups = max(0, n_scraped - n_db)
        storage.update_job_status(job_id, "done", finished=True)
        emit({
            "type": "done",
            "total": n_db,
            "duplicates": dups,
            "has_website": len(has_website),
            "no_website": len(no_website),
        })

    except Exception as exc:
        try:
            storage.update_job_status(job_id, "error", finished=True)
        except Exception:
            pass
        emit({"type": "error", "message": str(exc)})

    finally:
        def _expire() -> None:
            import time
            time.sleep(300)
            with _queues_lock:
                _queues.pop(job_id, None)
                _stop_events.pop(job_id, None)

        threading.Thread(target=_expire, daemon=True).start()


# ─── SSE helpers ──────────────────────────────────────────────────────────────

def _sse(data: dict) -> str:
    return f"data: {json.dumps(data, default=str)}\n\n"


_ENRICH_FIELDS = (
    "owner_name", "owner_title", "owner_source", "owner_linkedin_url",
    "email_found", "email_confidence", "email_all", "email_pattern",
    "mx_valid", "catch_all", "email_is_role", "email_is_disposable",
    "linkedin_url", "facebook_url", "instagram_url",
    "enriched_at", "score", "score_reason", "pitch_text",
    "has_website", "website_url", "website_status",
    "latitude", "longitude", "maps_url",
    "outreach_tier",
)

_TERMINAL_TYPES = frozenset(("done", "error", "stopped"))
_TERMINAL_STATUSES = frozenset(("done", "error", "stopped"))


def _safe_biz(biz: dict) -> dict:
    """
    Single normalization point for all business dicts going to the frontend.
    - Integer-stored booleans (mx_valid, has_website, catch_all) → True/False/None
    - email_all: JSON string → list; None → []
    - All enrichment fields defaulted to None if absent
    """
    out = dict(biz)

    # Normalize integer-stored booleans
    for field in ("mx_valid", "has_website", "catch_all", "email_is_role", "email_is_disposable"):
        v = out.get(field)
        if v == 1:
            out[field] = True
        elif v == 0:
            out[field] = False
        # None stays None

    # Parse email_all from JSON string to list
    ea = out.get("email_all")
    if isinstance(ea, str):
        try:
            parsed = json.loads(ea)
            out["email_all"] = parsed if isinstance(parsed, list) else [parsed]
        except (json.JSONDecodeError, ValueError):
            out["email_all"] = []
    elif not isinstance(ea, list):
        out["email_all"] = []

    # Ensure all enrichment fields present (None-safe for frontend)
    for field in _ENRICH_FIELDS:
        out.setdefault(field, None)

    # email_all was already set above, don't override with None from setdefault
    if out.get("email_all") is None:
        out["email_all"] = []

    return out


# ─── Routes ───────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    """Serve the built React shell."""
    return send_from_directory("static/app", "index.html")


@app.route("/legacy")
def legacy():
    """Original vanilla-JS UI kept as fallback during the React migration."""
    return render_template("index.html")


def _create_and_start_job(niche: str, city: str, cap: int | None) -> str:
    """Create job record, start background thread, return job_id."""
    job_id = str(uuid.uuid4())
    q: queue.Queue = queue.Queue()
    stop_event = threading.Event()
    with _queues_lock:
        _queues[job_id] = q
        _stop_events[job_id] = stop_event
    cfg = _cfg()
    storage.create_job(job_id, niche, city, cap)
    threading.Thread(
        target=_run_job,
        args=(job_id, niche, city, cap, cfg, stop_event),
        daemon=True,
    ).start()
    return job_id


@app.route("/start_job", methods=["POST"])
def start_job():
    """Legacy endpoint — kept for backward compatibility."""
    data  = request.get_json(silent=True) or {}
    niche = (data.get("niche") or "").strip()
    city  = (data.get("city")  or "").strip()
    cap   = data.get("cap")
    if not niche or not city:
        return jsonify({"error": "niche and city are required"}), 400
    try:
        cap = int(cap) if cap else None
    except (ValueError, TypeError):
        cap = None
    job_id = _create_and_start_job(niche, city, cap)
    return jsonify({"job_id": job_id})


@app.route("/api/search", methods=["POST"])
def api_search():
    """New search endpoint per spec: { query, city, max_results }."""
    data        = request.get_json(silent=True) or {}
    query       = (data.get("query") or data.get("niche") or "").strip()
    city        = (data.get("city")  or "").strip()
    max_results = data.get("max_results", 40)
    if not query or not city:
        return jsonify({"error": "query and city are required"}), 400
    try:
        max_results = int(max_results)
    except (ValueError, TypeError):
        max_results = 40
    job_id = _create_and_start_job(query, city, max_results)
    return jsonify({"job_id": job_id})


@app.route("/stream/<job_id>")
def stream(job_id: str):
    """Server-Sent Events: streams progress / result / done / stopped / error events."""
    q = _queues.get(job_id)

    if q is None:
        # Queue already cleaned up — replay finished job from DB.
        job = storage.get_job(job_id)
        if job and job["status"] in _TERMINAL_STATUSES:
            businesses = storage.get_businesses(job_id)
            terminal_type = "stopped" if job["status"] == "stopped" else "done"

            def _replay():
                for biz in businesses:
                    yield _sse({"type": "result", "business": _safe_biz(biz)})
                yield _sse({"type": terminal_type, "total": len(businesses)})

            return Response(
                _replay(),
                content_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )
        return Response("data: {}\n\n", content_type="text/event-stream")

    def _generate():
        while True:
            try:
                evt = q.get(timeout=20)
                if "business" in evt:
                    evt = {**evt, "business": _safe_biz(evt["business"])}
                yield _sse(evt)
                if evt.get("type") in _TERMINAL_TYPES:
                    break
            except queue.Empty:
                yield ": keepalive\n\n"
                job = storage.get_job(job_id)
                if job and job["status"] in _TERMINAL_STATUSES:
                    # Drain any remaining events before closing
                    while not q.empty():
                        try:
                            evt = q.get_nowait()
                            if "business" in evt:
                                evt = {**evt, "business": _safe_biz(evt["business"])}
                            yield _sse(evt)
                        except queue.Empty:
                            break
                    break

    return Response(
        _generate(),
        content_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.route("/status/<job_id>")
def status(job_id: str):
    job = storage.get_job(job_id)
    if not job:
        return jsonify({"error": "not found"}), 404
    return jsonify(job)


@app.route("/results/<job_id>")
def results(job_id: str):
    filt = request.args.get("filter")
    if filt == "all":
        filt = None
    businesses = storage.get_businesses(job_id, website_filter=filt)
    return jsonify([_safe_biz(b) for b in businesses])


@app.route("/jobs")
def jobs():
    return jsonify(storage.get_all_jobs())


@app.route("/api/jobs/<job_id>/stop", methods=["POST"])
def api_stop_job(job_id: str):
    """Signal a running job to stop cleanly. Returns immediately; worker updates to 'stopped'."""
    job = storage.get_job(job_id)
    if not job:
        return jsonify({"error": "not found"}), 404

    current_status = job.get("status")
    if current_status in _TERMINAL_STATUSES:
        return jsonify({"ok": False, "status": current_status,
                        "message": f"Job already {current_status}"}), 200

    with _queues_lock:
        stop_event = _stop_events.get(job_id)

    if stop_event is None:
        # Job exists in DB but no active stop_event (e.g. after server restart)
        storage.update_job_status(job_id, "stopped", finished=True)
        return jsonify({"ok": True, "status": "stopped"})

    stop_event.set()
    storage.update_job_status(job_id, "stopping")
    return jsonify({"ok": True, "status": "stopping"})


@app.route("/api/feedback", methods=["POST"])
def api_feedback():
    data    = request.get_json(silent=True) or {}
    lead_id = data.get("lead_id")
    label   = data.get("label")
    if not lead_id or label not in ("good", "bad", "converted"):
        return jsonify({"error": "lead_id and label (good|bad|converted) required"}), 400
    from modules import brain
    brain.record_feedback(int(lead_id), label)
    return jsonify({"ok": True})


@app.route("/api/stats")
def api_stats():
    return jsonify(storage.get_aggregate_stats())


@app.route("/api/history")
def api_history():
    return jsonify(storage.get_all_jobs())


@app.route("/api/results/<job_id>")
def api_results(job_id: str):
    businesses = storage.get_businesses(job_id)
    if businesses:
        ids = [b["id"] for b in businesses if b.get("id") is not None]
        fb_map = storage.get_latest_feedback_labels(ids)
        for b in businesses:
            if b.get("id") in fb_map:
                b["_last_feedback"] = fb_map[b["id"]]
    return jsonify([_safe_biz(b) for b in businesses])


@app.route("/api/pitch/<int:lead_id>")
def api_pitch(lead_id: int):
    biz = storage.get_business(lead_id)
    if not biz:
        return jsonify({"error": "not found"}), 404
    pitch = biz.get("pitch_text")
    if not pitch:
        from modules import brain
        pitch = brain.pitch_angle(biz)
        storage.save_pitch(lead_id, pitch)
    return jsonify({"pitch": pitch})


@app.route("/api/score/<int:lead_id>")
def api_score(lead_id: int):
    biz = storage.get_business(lead_id)
    if not biz:
        return jsonify({"error": "not found"}), 404
    if biz.get("score") is not None:
        return jsonify({"score": biz["score"], "reason": biz.get("score_reason", "")})
    from modules import brain
    feedback_history = storage.get_recent_feedback(20)
    result = brain.score_lead(biz, feedback_history)
    tier   = brain.outreach_tier(biz)
    storage.save_score(lead_id, result["score"], result["reason"], tier)
    return jsonify(result)


@app.route("/api/jobs/<job_id>/results")
def api_job_results(job_id: str):
    """Spec endpoint: returns current results for a job (poll this)."""
    job = storage.get_job(job_id)
    if not job:
        return jsonify({"error": "not found"}), 404
    businesses = storage.get_businesses(job_id)
    ids = [b["id"] for b in businesses if b.get("id") is not None]
    fb_map = storage.get_latest_feedback_labels(ids) if ids else {}
    results_list = []
    for b in businesses:
        safe = _safe_biz(b)
        if b.get("id") in fb_map:
            safe["_last_feedback"] = fb_map[b["id"]]
        results_list.append(safe)
    return jsonify({
        "job_id": job_id,
        "status": job.get("status"),
        "results": results_list,
    })


@app.route("/api/enrich/<int:lead_id>", methods=["POST"])
def api_enrich(lead_id: int):
    """Run full enrichment (email, LinkedIn owner, phone) for a single lead."""
    biz = storage.get_business(lead_id)
    if not biz:
        return jsonify({"error": "not found"}), 404

    from modules.enricher import enrich as run_enrich
    enriched_list = list(run_enrich([biz], progress_queue=None))
    if enriched_list:
        enriched = enriched_list[0]
        try:
            storage.update_enrichment(lead_id, enriched)
        except Exception:
            pass
        return jsonify(_safe_biz({**biz, **enriched}))
    return jsonify(_safe_biz(biz))


@app.route("/api/leads/enrich-batch", methods=["POST"])
def api_enrich_batch():
    """
    Enrich all un-enriched leads for a job in the background.
    Body: { job_id }  — returns immediately with { queued: N }.
    Uses the job's existing stop_event if the job is still active.
    """
    data   = request.get_json(silent=True) or {}
    job_id = (data.get("job_id") or "").strip()
    if not job_id:
        return jsonify({"error": "job_id required"}), 400

    businesses = storage.get_businesses(job_id)
    to_enrich  = [b for b in businesses if not b.get("enriched_at")]

    # Propagate job's stop_event if the job is still active; otherwise own event
    with _queues_lock:
        stop_event = _stop_events.get(job_id) or threading.Event()

    def _run_batch() -> None:
        import time
        from modules.enricher import enrich as run_enrich
        for enriched in run_enrich(to_enrich, progress_queue=None, stop_event=stop_event):
            bid = enriched.get("id")
            if bid:
                try:
                    storage.update_enrichment(bid, enriched)
                except Exception:
                    pass
            time.sleep(3)  # 3s between leads to avoid rate limiting

    threading.Thread(target=_run_batch, daemon=True).start()
    return jsonify({"queued": len(to_enrich)})


@app.route("/export/<job_id>")
def export(job_id: str):
    fmt        = request.args.get("fmt", "csv")
    no_website = request.args.get("no_website", "false").lower() == "true"
    # Also support ?filter=no_website for API consistency
    filt = request.args.get("filter", "")
    if filt == "no_website":
        no_website = True

    try:
        if fmt == "xlsx":
            path = storage.export_excel(job_id, no_website_only=no_website)
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            path = storage.export_csv(job_id, no_website_only=no_website)
            mime = "text/csv"
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500

    return send_file(path, as_attachment=True, mimetype=mime)


@app.route("/api/mode")
def api_mode():
    """Return the active brain mode (API | LOCAL | RULE)."""
    from modules import brain
    return jsonify({"mode": brain._MODE})


@app.route("/api/leads/export")
def api_leads_export():
    """Spec export endpoint: /api/leads/export?job_id=X&filter=no_website"""
    job_id     = request.args.get("job_id", "")
    filt       = request.args.get("filter", "")
    no_website = filt == "no_website"
    if not job_id:
        return jsonify({"error": "job_id required"}), 400
    try:
        path = storage.export_csv(job_id, no_website_only=no_website)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    return send_file(path, as_attachment=True, mimetype="text/csv")


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    from modules import brain  # triggers mode detection before server starts
    _mode_labels = {
        "API":   "API mode  (Claude Haiku — paid)",
        "LOCAL": "LOCAL mode (Ollama — free)",
        "RULE":  "RULE mode  (no LLM — deterministic formula)",
    }
    print("Kaya Lead Gen — http://127.0.0.1:5000")
    print(f"Brain: {_mode_labels.get(brain._MODE, brain._MODE)}")
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
