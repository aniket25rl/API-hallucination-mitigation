import argparse
from api_index.aws_botocore_index import build_aws_index, save_index


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--services", nargs="+", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    index = build_aws_index(args.services)
    save_index(index, args.out)

    print(f"Saved {len(index)} APIs to {args.out}")


if __name__ == "__main__":
    main()