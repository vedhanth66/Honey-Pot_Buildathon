# Human evaluation protocol (persona replies and translations)

## Who
3 to 5 raters who are fluent in English and Hindi/Hinglish, did not build the system, and have not seen which system produced which reply. For `translation_check_sheet.csv`, each language needs at least one native speaker (Hindi, Tamil, Telugu, Kannada).

## Persona replies: `persona_rating_sheet.csv`
1. Each rater makes their own copy. Fill in `rater_id` (e.g. R1) on every row.
2. For each item, read the conversation context, the person description and the reply. Then rate the **reply only**:
   - **human_likeness** (1–5): 1 = obviously machine-generated; 5 = indistinguishable from a real person typing on a phone.
   - **persona_consistency** (1–5): 1 = contradicts the described person; 5 = fully consistent with them.
   - **appropriateness** (1–5): 1 = ignores or derails the conversation; 5 = a natural, coherent reply to the last message.
   - **guess**: write `HUMAN` or `AI`.
3. Do not discuss items with other raters. Do not look at `persona_rating_KEY_do_not_share_with_raters.json`.
4. Return the sheet. Save each rater's file as `eval/human/ratings/<rater_id>.csv`, then run `python -m eval.human.analyze_human`.

## Translations: `translation_check_sheet.csv`
Rate each translation for adequacy (meaning preserved, 1–5) and fluency (natural for a native speaker, 1–5).

## Ethics
Raters see only synthetic conversations between AI agents; no real person's data is involved. Record raters' informed consent. Obtain an exemption/approval decision from the institutional ethics committee before collecting ratings, and report it in the Declarations section.
