import json
import os
from typing import Dict

import torch
from transformers import AutoTokenizer

from .model import LanguageModel

# Paths are resolved relative to this package so the module works
# regardless of the caller's working directory.
_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
_TOKENIZER_DIR = os.path.join(_PACKAGE_DIR, "tokenizer")
_CLASSES_PATH = os.path.join(_PACKAGE_DIR, "classes.json")
_WEIGHTS_PATH = os.path.join(_PACKAGE_DIR, "language_detection_model.pth")


class LanguageDetector:
    """Detects the language of a text string.

    Loads the model, tokenizer and class mapping once on construction,
    then can be reused for many predictions.
    """

    def __init__(self) -> None:
        with open(_CLASSES_PATH) as file:
            classes_dict = json.load(file)

        # Map class index -> language code (e.g. "0" -> "fr").
        self._index_to_lang = {
            int(index): lang for index, lang in classes_dict.items()
            if isinstance(index, str) and index.isdigit()
        }

        self._tokenizer = AutoTokenizer.from_pretrained(_TOKENIZER_DIR)

        self._model = LanguageModel()
        self._model.load_state_dict(
            torch.load(_WEIGHTS_PATH, weights_only=True)
        )
        self._model.eval()

    def detect(self, text: str) -> Dict[str, float]:
        """Return a probability distribution over the 16 languages.

        The result maps each language code (e.g. "fr", "es") to its
        predicted probability, with all probabilities summing to 1.
        """
        tokenized = self._tokenizer(
            text,
            return_tensors="pt",
            padding="max_length",
            max_length=15,
            truncation=True,
        )["input_ids"].long()

        with torch.no_grad():
            logits = self._model(tokenized)
            probs = torch.softmax(logits, dim=1).squeeze(0)

        return {
            self._index_to_lang[i]: float(probs[i].item())
            for i in range(len(self._index_to_lang))
        }

    def predict(self, text: str) -> str:
        """Return the single most likely language code for the text."""
        distribution = self.detect(text)
        return max(distribution, key=lambda lang: distribution[lang])
