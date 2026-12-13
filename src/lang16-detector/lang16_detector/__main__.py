import sys

from .detector import LanguageDetector


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python -m lang16_detector \"<text>\"")
        sys.exit(1)

    text = sys.argv[1]
    detector = LanguageDetector()
    distribution = detector.detect(text)

    for lang, prob in sorted(
        distribution.items(), key=lambda item: item[1], reverse=True
    ):
        print(f"{lang}: {prob:.4f}")


if __name__ == "__main__":
    main()