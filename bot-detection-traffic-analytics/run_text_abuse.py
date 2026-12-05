"""Run the text-message abuse classifier and print its report as JSON."""
import json

from botdetect import text_abuse


def main():
    report = text_abuse.run()
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
