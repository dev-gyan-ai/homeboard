"""Create the S3 bucket in the local object store if it is missing (idempotent)."""

import os
import time

import boto3
from botocore.exceptions import ClientError


def main() -> None:
    client = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT_URL"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["S3_SECRET_ACCESS_KEY"],
        region_name="us-east-1",
    )
    bucket = os.environ["S3_BUCKET"]
    for attempt in range(10):
        try:
            client.head_bucket(Bucket=bucket)
            print(f"bucket {bucket} exists")
            return
        except ClientError as err:
            if err.response["Error"]["Code"] not in ("404", "NoSuchBucket", "NotFound"):
                raise
            client.create_bucket(Bucket=bucket)
            print(f"bucket {bucket} created")
            return
        except Exception:
            if attempt == 9:
                raise
            time.sleep(2)


if __name__ == "__main__":
    main()
