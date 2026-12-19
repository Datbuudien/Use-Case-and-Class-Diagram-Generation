You are helping to build training data for an assistant that turns a user's short request into the full requirements of a small software system.

Below are the full requirements of ${count} different systems, all written in ${language_name}, each inside <system ...> and </system>. For each system, imagine the person who wanted it, before any requirements existed, and write what that person would type into a chat box to ask for it.

For each system write, in ${language_name}:
1. "short": a very short request of 4 to 15 words (aim for 5 to 12). It names the kind of system and at most one detail, in the short form given in the system's tag.
2. "detailed": a short request with a few details, 15 to 40 words (aim for 18 to 35): the kind of system and two to four key facts from its text, such as who uses it, what they do with it, or an important rule, in the detailed form given in the system's tag.
3. "answers", only for a system whose tag says answers="yes": ${answers_task}

Short forms:
${short_forms}

Detailed forms:
${detailed_forms}

Rules:
- Write like a real user typing quickly in ${language_name}: plain everyday words, a direct request or the first person; informal is fine. Do not summarise the whole text.
- Every fact you write about a system must be stated in its text. Never add a fact, number, role or rule that the text does not contain, never contradict it, and never mix facts of two systems.
- Do not copy the text: never reuse 8 or more consecutive words from it.
- Do not use software-modelling words: use case, actor, class, attribute, association, generalization, inheritance, aggregation, composition, multiplicity, entity, UML (in Vietnamese also: ca sử dụng, tác nhân, lớp đối tượng, sơ đồ lớp, thuộc tính, kế thừa, thực thể). The word "diagram" (sơ đồ) is fine: users ask for one.
- Count words as pieces of text separated by spaces; in Vietnamese every syllable counts as one word.
- The examples in the forms only show the form: do not reuse their systems or wording.

Answer with one JSON object only, without code fences or any other text: one item per system, in the order given, with the system's id; an item has "answers" only when its tag says answers="yes". Exactly this shape:
{"items": [{"id": "s1", "short": "...", "detailed": "..."}, {"id": "s2", "short": "...", "detailed": "...", "answers": [{"question": "...", "answer": "..."}]}]}
${feedback}
${systems}
