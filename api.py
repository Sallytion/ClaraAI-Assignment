"""
Clara AI — REST API Service
Exposes the run.py pipeline orchestrator over HTTP on localhost:8089.

Endpoints
---------
GET  /                                   Health check + API info
GET  /accounts                           List all accounts in dataset/
POST /run                                Trigger a pipeline run (returns job_id)
GET  /jobs                               List all jobs
GET  /jobs/{job_id}                      Poll status & captured logs
DELETE /jobs/{job_id}                    Remove a finished job from history
GET  /outputs/{account_id}              List output files for an account
GET  /outputs/{account_id}/{version}    List files inside v1 or v2
GET  /outputs/{account_id}/{version}/{filename}   Download / read an output file
GET  /changelog/{account_id}            Return changelog JSON + markdown
"""

import io
import json
import os
import sys
import uuid
import contextlib
from datetime import datetime, timezone
from typing import Optional, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, PlainTextResponse, FileResponse
from pydantic import BaseModel
from dotenv import load_dotenv

# ── Bootstrap ────────────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))
sys.path.insert(0, BASE_DIR)

from run import (
    discover_accounts,
    ensure_dirs,
    run_pipeline_a,
    run_pipeline_b,
    run_all,
    DATASET_DIR,
    OUTPUTS_DIR,
)

# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Clara AI API",
    description="REST interface for the Clara AI Automation Pipeline Orchestrator",
    version="1.0.0",
)

# ── Job store (in-memory) ────────────────────────────────────────────────────
_jobs: dict[str, dict] = {}


# ── Pydantic models ──────────────────────────────────────────────────────────
class RunRequest(BaseModel):
    account: Optional[str] = None
    pipeline: Literal["a", "b", "both"] = "both"
    skip_transcribe: bool = False


# ── Job execution helper ─────────────────────────────────────────────────────

def _execute_job(job_id: str, account: Optional[str], pipeline: str, skip_transcribe: bool):
    """Run the requested pipeline(s), capturing all stdout/stderr into the job log."""
    job = _jobs[job_id]
    job["status"] = "running"
    job["started_at"] = datetime.now(timezone.utc).isoformat()

    buf = io.StringIO()

    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            if account:
                account_dir = os.path.join(DATASET_DIR, account)
                if not os.path.exists(account_dir):
                    raise ValueError(f"Account directory not found: {account_dir}")
                accounts = [account]
            else:
                accounts = discover_accounts()

            if pipeline == "a":
                results = {}
                for acc in accounts:
                    ensure_dirs(acc)
                    ok = run_pipeline_a(acc, skip_transcribe)
                    results[acc] = "success" if ok else "skipped"

            elif pipeline == "b":
                results = {}
                for acc in accounts:
                    ensure_dirs(acc)
                    ok = run_pipeline_b(acc, skip_transcribe)
                    results[acc] = "success" if ok else "skipped"

            else:  # both
                raw = run_all(accounts, skip_transcribe)
                results = {
                    **{acc: "success" for acc in raw["success"]},
                    **{acc: "skipped" for acc in raw["skipped"]},
                    **{acc: "failed"  for acc in raw["failed"]},
                }

        job["status"] = "completed"
        job["results"] = results

    except Exception as exc:
        buf.write(f"\n\nFATAL ERROR: {exc}\n")
        job["status"] = "failed"
        job["error"] = str(exc)

    finally:
        job["logs"] = buf.getvalue()
        job["finished_at"] = datetime.now(timezone.utc).isoformat()


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/", summary="Health check & API info")
def root():
    return {
        "service": "Clara AI API",
        "status": "ok",
        "version": "1.0.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "endpoints": {
            "accounts":   "GET  /accounts",
            "run":        "POST /run",
            "jobs":       "GET  /jobs",
            "job_detail": "GET  /jobs/{job_id}",
            "outputs":    "GET  /outputs/{account_id}",
            "file":       "GET  /outputs/{account_id}/{version}/{filename}",
            "changelog":  "GET  /changelog/{account_id}",
        },
    }


@app.get("/accounts", summary="List all accounts in dataset/")
def list_accounts():
    if not os.path.exists(DATASET_DIR):
        raise HTTPException(status_code=404, detail="dataset/ directory not found")
    accounts = sorted([
        d for d in os.listdir(DATASET_DIR)
        if os.path.isdir(os.path.join(DATASET_DIR, d))
    ])
    return {"accounts": accounts, "count": len(accounts)}


@app.post("/run", summary="Run a pipeline and wait for it to finish")
def trigger_run(req: RunRequest):
    """
    Run a pipeline synchronously — waits for completion and returns a summary.

    - **account**: account_id to process (`null` = all accounts)
    - **pipeline**: `"a"`, `"b"`, or `"both"` (default `"both"`)
    - **skip_transcribe**: skip STT step if transcripts already exist
    """
    if req.account:
        account_dir = os.path.join(DATASET_DIR, req.account)
        if not os.path.exists(account_dir):
            raise HTTPException(
                status_code=404,
                detail=f"Account '{req.account}' not found in dataset/",
            )

    job_id = str(uuid.uuid4())
    _jobs[job_id] = {
        "job_id": job_id,
        "status": "queued",
        "account": req.account,
        "pipeline": req.pipeline,
        "skip_transcribe": req.skip_transcribe,
        "queued_at": datetime.now(timezone.utc).isoformat(),
        "started_at": None,
        "finished_at": None,
        "logs": "",
        "results": None,
        "error": None,
    }

    # Run synchronously — block until done
    _execute_job(job_id, req.account, req.pipeline, req.skip_transcribe)

    job = _jobs[job_id]
    status_code = 200 if job["status"] == "completed" else 500

    summary = {
        "job_id":        job_id,
        "status":        job["status"],
        "pipeline":      req.pipeline,
        "account":       req.account,
        "started_at":    job["started_at"],
        "finished_at":   job["finished_at"],
        "results":       job["results"],
        "error":         job["error"],
    }

    return JSONResponse(content=summary, status_code=status_code)


@app.get("/jobs", summary="List all jobs")
def list_jobs():
    jobs_summary = [
        {
            "job_id":      j["job_id"],
            "status":      j["status"],
            "account":     j["account"],
            "pipeline":    j["pipeline"],
            "queued_at":   j["queued_at"],
            "finished_at": j["finished_at"],
        }
        for j in _jobs.values()
    ]
    # Most recent first
    jobs_summary.sort(key=lambda x: x["queued_at"], reverse=True)
    return {"jobs": jobs_summary, "count": len(jobs_summary)}


@app.get("/jobs/{job_id}", summary="Get job status and logs")
def get_job(job_id: str):
    if job_id not in _jobs:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found")
    return _jobs[job_id]


@app.delete("/jobs/{job_id}", summary="Remove a finished job from history")
def delete_job(job_id: str):
    if job_id not in _jobs:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found")
    job = _jobs[job_id]
    if job["status"] in ("queued", "running"):
        raise HTTPException(status_code=409, detail="Cannot delete a job that is still running")
    del _jobs[job_id]
    return {"message": f"Job '{job_id}' removed"}


@app.get("/outputs/{account_id}", summary="List output versions for an account")
def list_outputs(account_id: str):
    out_dir = os.path.join(OUTPUTS_DIR, account_id)
    if not os.path.exists(out_dir):
        raise HTTPException(status_code=404, detail=f"No outputs found for account '{account_id}'")

    tree = {}
    for version in sorted(os.listdir(out_dir)):
        version_dir = os.path.join(out_dir, version)
        if os.path.isdir(version_dir):
            tree[version] = sorted(os.listdir(version_dir))

    return {"account_id": account_id, "outputs": tree}


@app.get("/outputs/{account_id}/{version}", summary="List files in a version folder")
def list_version_files(account_id: str, version: str):
    version_dir = os.path.join(OUTPUTS_DIR, account_id, version)
    if not os.path.exists(version_dir):
        raise HTTPException(
            status_code=404,
            detail=f"Version '{version}' not found for account '{account_id}'",
        )
    files = sorted(os.listdir(version_dir))
    return {"account_id": account_id, "version": version, "files": files}


@app.get("/outputs/{account_id}/{version}/{filename}", summary="Download / read an output file")
def get_output_file(account_id: str, version: str, filename: str):
    file_path = os.path.join(OUTPUTS_DIR, account_id, version, filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail=f"File not found: {file_path}")

    if filename.endswith(".json"):
        with open(file_path, "r", encoding="utf-8") as f:
            return JSONResponse(content=json.load(f))
    elif filename.endswith(".txt") or filename.endswith(".md"):
        with open(file_path, "r", encoding="utf-8") as f:
            return PlainTextResponse(content=f.read())
    else:
        return FileResponse(file_path)


@app.get("/changelog/{account_id}", summary="Get changelog for an account")
def get_changelog(account_id: str):
    changelog_dir = os.path.join(BASE_DIR, "changelog", account_id)
    if not os.path.exists(changelog_dir):
        raise HTTPException(
            status_code=404,
            detail=f"No changelog found for account '{account_id}'",
        )

    result: dict = {"account_id": account_id}

    json_path = os.path.join(changelog_dir, "changelog.json")
    if os.path.exists(json_path):
        with open(json_path, "r", encoding="utf-8") as f:
            result["changelog_json"] = json.load(f)

    md_path = os.path.join(changelog_dir, "changes.md")
    if os.path.exists(md_path):
        with open(md_path, "r", encoding="utf-8") as f:
            result["changes_md"] = f.read()

    if not result.get("changelog_json") and not result.get("changes_md"):
        raise HTTPException(
            status_code=404,
            detail=f"Changelog directory exists but contains no recognised files",
        )

    return result


# ── Entry-point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api:app", host="0.0.0.0", port=8089, reload=False)
