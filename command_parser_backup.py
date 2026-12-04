
import re
import json
from rapidfuzz import fuzz

CARDS = [
    "Knight",
    "Archers",
    "Giant",
    "Fireball",
    "Valkyrie",
    "Mini Pekka",
    "Hog Rider",
    "Wizard",
    "Musketeer",
    "Goblin Barrel",
    "Skeleton Army",
    "Arrows",
    "Baby Dragon",
    "Bomber",
    "Witch",
    "Prince",
    "Mega Knight",
    "Royal Giant",
    "Ice Spirit",
    "Tesla"
]

ALIASES = {
    "fire ball": "fireball",
    "mini pecka": "mini pekka",
    "mini p e k k a": "mini pekka",
    "hog writer": "hog rider",
    "valkery": "valkyrie",
    "valkary": "valkyrie",
    "valk": "valkyrie",
    "archer": "archers",
    "arrow": "arrows",
    "gaint": "giant",
    "centre": "middle",
    "center": "middle",
    "top": "upper",
    "bottom": "lower"
}


def normalize(text):
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    text = " ".join(text.split())

    for old, new in ALIASES.items():
        text = re.sub(
            r"\b" + re.escape(old) + r"\b",
            new,
            text
        )

    return text


def parse_location(text):

    def has(word):
        return bool(
            re.search(r"\b" + word + r"\b", text)
        )

    upper = has("upper")
    lower = has("lower")
    left = has("left")
    right = has("right")
    middle = has("middle")
    bridge = has("bridge")

    if upper and lower:
        return None

    if left and right:
        return None

    if bridge:
        if upper or lower or middle:
            return None

        if left:
            return "left bridge"

        if right:
            return "right bridge"

        return None

    if middle and (left or right):
        if upper or lower:
            return None

        return "left" if left else "right"

    if left:
        horizontal = "left"

    elif right:
        horizontal = "right"

    elif middle:
        horizontal = "middle"

    else:
        return None

    if upper:
        return "upper " + horizontal

    if lower:
        return "lower " + horizontal

    return horizontal


def find_card(text):

    remaining = text
    found = []

    # Exact card matching first
    for card in sorted(
        CARDS, key=len, reverse=True
    ):
        pattern = (
            r"\b" + re.escape(card.lower()) + r"\b"
        )

        if re.search(pattern, remaining):
            found.append(card)
            remaining = re.sub(
                pattern, " ", remaining
            )

    if len(found) == 1:
        return found[0], remaining

    if len(found) > 1:
        return None, text

    # Extract possible card name
    match = re.search(
        r"\b(?:drop|deploy|place|send|cast|use)"
        r"\s+(.+?)"
        r"(?=\s+(?:in|on|at|to|left|right|"
        r"upper|lower|middle|bridge)\b|$)",
        text
    )

    if not match:
        return None, text

    candidate = match.group(1).strip()
    candidate = re.sub(
        r"^(?:a|the)\s+", "", candidate
    )

    scores = sorted(
        [
            (
                fuzz.ratio(candidate, card.lower()),
                card
            )
            for card in CARDS
        ],
        reverse=True
    )

    best_score, best_card = scores[0]
    second_score = scores[1][0]

    # Reject uncertain matches
    if best_score < 85:
        return None, text

    if best_score - second_score < 10:
        return None, text

    remaining = re.sub(
        r"\b" + re.escape(candidate) + r"\b",
        " ",
        text,
        count=1
    )

    print(
        f"Suggested correction: "
        f"{candidate} -> {best_card}"
    )

    # Do not execute guessed cards automatically
    print("Uncertain card name. Repeat command.")

    return None, text


def parse_commands(text):

    text = normalize(text)

    if re.search(
        r"\b(not|never|cancel|stop|don t)\b",
        text
    ):
        return []

    parts = re.split(
        r"\b(?:and then|followed by|then|and)\b",
        text
    )

    commands = []

    for part in parts:

        card, remaining = find_card(part)

        if card is None:
            return []

        location = parse_location(remaining)

        if location is None:
            return []

        commands.append({
            "card": card,
            "location": location,
            "action": "deploy"
        })

    return commands


if __name__ == "__main__":

    print("RoyaleVoice Enhanced Command Engine")

    while True:

        text = input("\nEnter command: ")

        if text.lower() == "exit":
            break

        commands = parse_commands(text)

        if commands:
            print(json.dumps(commands, indent=4))

        else:
            print("Invalid command. Please repeat.")
