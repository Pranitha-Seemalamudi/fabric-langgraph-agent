"""CLI runner — test the pipeline without Streamlit."""
import sys
from dotenv import load_dotenv

load_dotenv()

from src.graph.pipeline import run_pipeline


def main():
    question = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else "Which region has the highest revenue?"
    print(f"\nQuestion: {question}\n{'='*60}")

    result = run_pipeline(question)

    print("\n--- AGENT STEPS ---")
    for i, step in enumerate(result["steps"], 1):
        print(f"\nStep {i}:\n{step}")

    print("\n--- FINAL REPORT ---")
    print(result["report"])


if __name__ == "__main__":
    main()
