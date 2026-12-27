import argparse
import json
from pathlib import Path

from pydantic import ValidationError

from .engine import evaluate
from .models import Request


def main():
    parser = argparse.ArgumentParser(
        description="Check structured USD quotes. Amounts in cents."
    )
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        request = Request.model_validate_json(args.input.read_bytes())
        print(json.dumps({"unit": "USD cents", "reports": evaluate(request)}, indent=2))
    except ValidationError as exc:
        parser.error(str(exc.errors(include_input=False, include_url=False)))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
