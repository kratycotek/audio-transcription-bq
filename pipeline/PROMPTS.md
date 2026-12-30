# How we ask Gemini for a transcript

Tested on 29 December 2026 with `gemini-3.5-flash-lite`. English calls only: 13 parts of 7 calls, each asked twice, compared
with the reference transcripts. 140 requests, $0.51. **The pipeline has used timed lines since
29 December.** "Current" below is the prompt it used before.

## Result

Better wording alone changed almost nothing. Changing the **shape of the answer** did: one entry for each turn, with its start
time, the speaker and the text ("timed lines").

| 26 answers each | Current | Clearer rules | Clearer rules + timed lines | Times written inside the text |
|---|---|---|---|---|
| Word error, ordinary calls (22) | 17.6% | 17.6% | **17.2%** | 19.3% |
| Word error, hold-message call (4) | 35.6% | 30.7% | **16.2%** | 25.0% |
| Words given to the right speaker, within one part (18) | 67% | 71% | **79%** | 74% |
| Worst answer | 37.5% | 35.5% | **26.8%** | 55.6% |
| Answers that got stuck and gave nothing | 1 | 1 | **0** | 0 |
| Gemini cost for one minute of audio | $0.00046 | $0.00046 | $0.00070 | $0.00054 |

- On ordinary calls the word error is about the same. The clear gains are the hold-message call, and speakers within a part.
- The start times are right: usually within 1 second of the reference. They count from the start of the file, not of the part.
- Times written inside the text are cheaper, but some answers skipped long stretches (56% error in the worst one).
- Getting stuck is too rare to compare with 26 answers.

Three more ideas were only tried on the first 6 parts, and did no better than clearer rules: rules in a system instruction,
no summary, and minimal thinking.

## Whole calls

Five calls whose references name the speakers, joined from their parts. Three runs each:

| Average over the calls | Current | Timed lines |
|---|---|---|
| Word error | 21.6% | **18.8%** |
| Words given to the right speaker | 60% | 61% |
| Voices told apart, 0 (chance) to 1 (perfect) | 0.05 | **0.24** |

The speaker gain mostly disappears on whole calls. The references give recorded voices and people the same label, labels change
from run to run, and the join can't always match them. Don't rely on the speaker labels.

## What the times also give us

- **A check for missing speech:** `stopped_early` compares the last turn with where `measure_recording` heard speech.
- **A simpler join (not built):** parts could be joined by time instead of by matching words.

## What we took from the research

- Leave the temperature alone: Google lists it as deprecated for 3.5 Flash-Lite, and its newer API ignores it
  ([what's new](https://aistudio.google.com/docs/whats-new-gemini-3.6)).
- Google's own transcription example asks for segments with a speaker and a time
  ([audio](https://aistudio.google.com/docs/audio)).
- Put the recording first and the instructions after it, and keep them clear and short
  ([prompting](https://aistudio.google.com/docs/prompting-strategies)). We already did the first.
- Naming the language helps Google's separate transcription model
  ([transcription](https://aistudio.google.com/docs/transcribe)), so it may help here. The new prompts say English.
- Other developers also see missing speech reported as a success, so the finish reason can't be trusted
  ([forum](https://discuss.ai.google.dev/t/gemini-3-5-transcribe-silently-drops-long-english-passages-in-vietnamese-english-audio-finishreason-stop/206900)).

## Limits

The reference transcripts have mistakes too, and leave out words like "um", so an error of 0% isn't possible. Five of the
seven calls are customer-service calls from one source, and only one has long hold messages.
