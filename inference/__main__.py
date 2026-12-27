"""Run sequential synthetic probes against an already loaded local model."""

import argparse
import json
from statistics import mean

import httpx

from .benchmark import PROBES, run
from .local import LocalModel, ModelError, local_client


def score(rows: list[dict]) -> dict:
    outcomes = [row["result"] for row in rows]
    usable = sum(result == "pass" or result.startswith("wrong:") for result in outcomes)
    metrics = {
        "probes": len(rows),
        "passed": outcomes.count("pass"),
        "usable": usable,
        "empty": outcomes.count("empty response"),
        "truncated": outcomes.count("truncated"),
        "other_failures": len(rows)
        - usable
        - outcomes.count("empty response")
        - outcomes.count("truncated"),
    }
    averages = {}
    for name in ("seconds", "reasoning_tokens", "total_tokens"):
        values = [row[name] for row in rows]
        averages["mean_" + name] = None if None in values else round(mean(values), 2)
    return {**metrics, **averages}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Exact loaded LM Studio instance ID")
    parser.add_argument("--only", choices=[p.name for p in PROBES])
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--thinking", choices=("off", "on", "default"))
    modes.add_argument(
        "--compare-thinking",
        action="store_true",
        help="Alternate which mode runs first for each pair",
    )
    parser.add_argument("--max-tokens", type=int, choices=(2048, 4096), default=2048)
    parser.add_argument(
        "--prompt-json",
        action="store_true",
        help="Supply the same schema in the prompt instead of constraining decoding. Tool probe unchanged.",
    )
    args = parser.parse_args()
    try:
        with local_client() as client:
            model = LocalModel.connect(client, args.model)
            if (
                args.compare_thinking or args.thinking in ("on", "off")
            ) and not model.supports_thinking:
                parser.error(
                    "Thinking controls require a Qwen3.5-family or Gemma 4 build advertising on/off support."
                )
            model.max_tokens = args.max_tokens
            labels = (
                ["off", "on"]
                if args.compare_thinking
                else [args.thinking or ("off" if model.qwen else "default")]
            )
            results: dict[str, list[dict]] = {label: [] for label in labels}
            print(
                f"Local only: {model.model_id} | max_tokens={model.max_tokens} | JSON={'prompt' if args.prompt_json else 'native'}",
                flush=True,
            )
            probes = [
                probe for probe in PROBES if not args.only or probe.name == args.only
            ]
            for index, probe in enumerate(probes):
                for label in labels if index % 2 == 0 else labels[::-1]:
                    model.thinking = None if label == "default" else label == "on"
                    row = run(model, probe, prompt_json=args.prompt_json)
                    results[label].append(row)
                    print(json.dumps({"mode": label, **row}), flush=True)
            for label, rows in results.items():
                print(f"{label}: {json.dumps(score(rows))}")
                if label != "default" and any(
                    row["reasoning_tokens"] is None
                    or (row["reasoning_tokens"] > 0) != (label == "on")
                    for row in rows
                ):
                    print(
                        f"Warning: reasoning usage does not confirm every {label} request."
                    )
            if any(r["result"] != "pass" for rows in results.values() for r in rows):
                raise SystemExit(1)
    except httpx.HTTPStatusError as exc:
        parser.error(
            f"LM Studio returned HTTP {exc.response.status_code}. Check model and structured output support."
        )
    except httpx.HTTPError:
        parser.error("Check the LM Studio server at 127.0.0.1:1234. No cloud fallback.")
    except ModelError as exc:
        parser.error(str(exc))
    except (KeyError, ValueError, TypeError):
        parser.error("Unexpected LM Studio response.")


if __name__ == "__main__":
    main()
