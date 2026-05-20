import json
from validation.stub_validator import validate_code

with open("aws_index.json") as f:
    aws_index = json.load(f)

code = """
import boto3
s3 = boto3.client("s3")
s3.listObjectsV2(Bucket="my-bucket", Prefix="logs/")
"""

ok, calls, issues = validate_code(code, aws_index, target_api="s3.listObjectsV2")

print("OK:", ok)
print("Calls:", calls)
print("Issues:", issues)