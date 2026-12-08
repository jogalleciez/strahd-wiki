# Entity discovery instructions

You are reading one batch of a Curse of Strahd campaign log kept by a player. Each session sits between `<<<SESSION <slug> | <title>>>>` and `<<<END <slug>>>>`.

List every **recurring or named** thing in this batch that deserves its own wiki page:

- `pc`: the party's player characters.
- `npc`: named people, creatures and monsters with a name (Strahd, Ireena, Madame Eva).
- `location`: named places (villages, buildings, regions, taverns, towers).
- `faction`: named groups, orders, clans, families acting as a group.
- `item`: named or unique objects (artifacts, the Sunsword, a specific book or card).

Skip generic nouns ("a wolf", "the tavern" with no name), real-world references, and rules terms.

The log spells names inconsistently. When several spellings clearly refer to the same thing, give one entry: pick the most frequent spelling as `name` and list the others in `variants`. If you are not sure two spellings are the same thing, give separate entries and set `uncertain: true` on both. Reuse a name from the "Already in the index" list exactly when it matches.

Answer with a JSON array only, no prose, matching:

```json
[
  {
    "name": "Knick",
    "type": "pc",
    "variants": ["Nac", "Knic", "Knick-Knac"],
    "sessions": ["2022-11-06", "2023-07-13"],
    "evidence": "Knick-Knac (3 ft tall, 32 lbs) - Forest gnome smuggler",
    "uncertain": false
  }
]
```

- `sessions`: the slugs from the `<<<SESSION` markers where this name appears.
- `evidence`: one short quote from the log that shows what the thing is. Quote; don't paraphrase.
- Use only what this batch says. Never add knowledge of the published adventure.
