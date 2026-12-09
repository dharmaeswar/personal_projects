"""AWS Lambda trigger: S3 delivery file -> contract check -> Glue job.

In production this module is the Lambda function behind the bronze S3
bucket. A new delivery file landing in bronze fires an S3 ObjectCreated
event; the Lambda validates the file's rows against the platform's schema
contract, quarantines contract breaks with a reason, and — only when the
file is clean — starts the Glue ETL job that carries the survivors into
the silver layer. A dirty file never starts a Glue run: the quarantine
report is the Lambda's output instead.

Runs locally with plain dicts: no boto3, no AWS account, nothing is
provisioned or executed in the cloud. ``handle_delivery_file`` is the
testable core; ``lambda_handler`` is the thin AWS entry point wrapping it.

AWS mapping:
  parse_s3_event        -> event["Records"][0]["s3"] (S3 ObjectCreated)
  validate_contract     -> the Glue job's first step, run early in Lambda
                          so bad files fail fast and cheap
  glue_job_arguments    -> StartJobRun arguments for the Glue ingest job
  lambda_handler        -> the deployed handler (handler.lambda_handler)
"""

from __future__ import annotations

from . import ingest


def parse_s3_event(event: dict) -> dict:
    """Extract bucket, key and platform from an S3 ObjectCreated event.

    Key layout is ``<platform>/YYYY-MM-DD/delivery.csv``; the platform is
    the first path segment. Raises ValueError on a malformed event, an
    empty Records list, or a key that carries no platform segment.
    """
    records = event.get("Records") if isinstance(event, dict) else None
    if not records:
        raise ValueError("S3 event has no Records")
    s3 = records[0].get("s3", {})
    bucket = s3.get("bucket", {}).get("name", "")
    key = s3.get("object", {}).get("key", "")
    if not bucket or not key:
        raise ValueError("S3 event record is missing bucket or key")
    segments = [seg for seg in key.split("/") if seg]
    if len(segments) < 3:
        raise ValueError(f"S3 key {key!r} has no <platform>/date/file layout")
    platform = segments[0]
    if platform not in ingest.PLATFORMS:
        raise ValueError(f"unknown platform {platform!r} in S3 key {key!r}")
    return {"bucket": bucket, "key": key, "platform": platform,
            "date": segments[1]}


def glue_job_arguments(location: dict, job_name: str) -> dict:
    """StartJobRun arguments for the Glue ingest job over one S3 file."""
    return {
        "Name": job_name,
        "Arguments": {
            "--S3_INPUT": f"s3://{location['bucket']}/{location['key']}",
            "--PLATFORM": location["platform"],
            "--RUN_DATE": location["date"],
            "--JOB_NAME": job_name,
        },
    }


def handle_delivery_file(event: dict, rows: list[dict],
                         job_name: str = "perf-marketing-prod-ingest") -> dict:
    """Validate one landed delivery file; start Glue only if it is clean.

    Returns a result dict: accepted rows, quarantined rows with reasons,
    and either the Glue StartJobRun payload or a ``glue_started: False``
    flag with the quarantine report when the file is dirty.
    """
    location = parse_s3_event(event)
    platform = location["platform"]
    accepted, quarantined = ingest.validate_contract(rows, platform)
    result = {
        "bucket": location["bucket"],
        "key": location["key"],
        "platform": platform,
        "accepted_rows": len(accepted),
        "quarantined_rows": len(quarantined),
        "quarantine": quarantined,
    }
    if quarantined:
        result["glue_started"] = False
        result["reason"] = (
            f"{len(quarantined)} row(s) broke the {platform} contract; "
            "Glue job not started"
        )
        return result
    result["glue_started"] = True
    result["glue_job"] = glue_job_arguments(location, job_name)
    return result


def lambda_handler(event: dict, context=None, rows: list[dict] | None = None) -> dict:
    """AWS entry point. ``rows`` is injected by tests; in production the
    handler reads the file from S3 itself before calling the core."""
    if rows is None:
        raise ValueError("no rows supplied: production reads the S3 object first")
    result = handle_delivery_file(event, rows)
    return {
        "statusCode": 200 if result["glue_started"] else 422,
        "body": result,
    }
