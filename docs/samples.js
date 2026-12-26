// Keep each answer with its exact source text. A word has no access to its sentence.
const readings = {
  explain: {
    title: "The island at low tide",
    sentences: [
      {
        text: "At low tide, a narrow causeway links the island to the mainland.",
        meaning: "When the water is low, a raised path connects the island to the shore.",
        question: "When can I walk to the island?",
        answer: "At low tide, when the path connects the two shores.",
        words: [
          {
            text: "causeway",
            meaning: "A raised road or path across water or wet ground.",
            question: "How is it different from a bridge?",
            answer: "A causeway usually rests on a raised bank of earth or stone. A bridge spans a gap with open space underneath."
          },
          {
            text: "low tide",
            meaning: "The point in the tidal cycle when the sea is at its lowest level.",
            question: "What’s the opposite?",
            answer: "High tide, when the sea reaches its highest level."
          }
        ]
      },
      {
        text: "By dusk, the sea has submerged the path and the lighthouse stands alone.",
        meaning: "By the time daylight fades, water covers the path and cuts off the lighthouse.",
        question: "Why does the lighthouse stand alone?",
        answer: "The sea has covered the path that led to it.",
        words: [
          {
            text: "dusk",
            meaning: "The time in the evening when daylight fades.",
            question: "How is it different from dawn?",
            answer: "Dusk is the fading light at the end of the day. Dawn is the first light in the morning."
          },
          {
            text: "submerged",
            meaning: "Covered or placed under water.",
            question: "What’s the base verb?",
            answer: "Submerge. “Submerged” can be its past tense or past participle."
          }
        ]
      }
    ]
  },
  translate: {
    title: "A message from the harbour",
    sentences: [
      {
        text: "Se nos escapó el último ferry.",
        meaning: "We missed the last ferry.",
        question: "Why not translate it as “escaped”?",
        answer: "“Se nos escapó” literally suggests it got away from us. In English, we’d say we missed it.",
        words: [
          { text: "escapó", meaning: "Escaped or got away.", question: "Which verb is this?", answer: "Escapar, in the third-person singular past tense." },
          { text: "último", meaning: "Last or final.", question: "How would I say “last time”?", answer: "La última vez. The ending changes because “vez” is feminine." }
        ]
      },
      {
        text: "¿Nos puedes recoger en el puerto?",
        meaning: "Can you pick us up at the harbour?",
        question: "How do I reply “I’m on my way”?",
        answer: "“Ya voy.” For a little more detail, “Ya voy para el puerto” means “I’m on my way to the harbour.”",
        words: [
          { text: "recoger", meaning: "To pick up, collect or gather.", question: "Can I use it for people?", answer: "Yes. “Voy a recogerte” means “I’m going to pick you up.”" },
          { text: "puerto", meaning: "A port or harbour.", question: "What’s the plural?", answer: "Puertos. For example, “dos puertos” means “two ports.”" }
        ]
      }
    ]
  },
  ask: {
    title: "The keeper’s log",
    sentences: [
      {
        text: "The keeper rang the fog bell every minute until the beam was visible from the pier.",
        meaning: "The keeper kept sounding the bell until someone on the pier could see the light.",
        question: "When did the bell stop?",
        answer: "It stopped when the light could be seen from the pier. The entry gives no exact time.",
        words: [
          { text: "fog bell", meaning: "A bell sounded to warn ships when fog makes it hard to see.", question: "Why use sound?", answer: "A ship’s crew may hear a warning even when they can’t see a light through the fog." },
          { text: "pier", meaning: "A raised structure that extends from the shore out over water.", question: "How do you pronounce it?", answer: "It sounds like “peer.”" }
        ]
      },
      {
        text: "Three boats entered the harbour before the fog lifted, and two more followed at noon.",
        meaning: "Three boats came in while it was foggy. Another two arrived at midday.",
        question: "How many boats arrived in all?",
        answer: "Five boats. Three arrived in the fog and two more came in at noon.",
        words: [
          { text: "harbour", meaning: "A sheltered area of water where boats can anchor.", question: "Is “harbor” also correct?", answer: "Yes. “Harbour” is British spelling and “harbor” is American spelling." },
          { text: "fog lifted", meaning: "The fog cleared and it became easier to see.", question: "Is “lifted” literal?", answer: "It means the fog cleared. It doesn’t have to move straight up." }
        ]
      }
    ]
  }
};

function normalizeSample(text) {
  return text.trim().toLowerCase().replace(/\s+/g, " ").replace(/^[¿¡]+|[.!?,]+$/g, "");
}

function matchSample(reading, selection) {
  const key = normalizeSample(selection);
  for (const sentence of reading.sentences) {
    if (normalizeSample(sentence.text) === key) return sentence;
    const word = sentence.words.find(item => normalizeSample(item.text) === key);
    if (word) return word;
  }
  if (normalizeSample(reading.sentences.map(item => item.text).join(" ")) === key) {
    return { meaning: reading.sentences.map(item => item.meaning).join(" ") };
  }
  return null;
}

// Ask and typed submissions share exactly the same selection-specific options.
function sampleQuestions(selected, example) {
  if (!selected) return [];
  const options = [];
  if (selected.question) options.push([selected.question, selected.answer]);
  const word = selected.question && !selected.words;
  let prompt = word ? "What does it mean?" : "Put it in simpler words";
  if (example === "translate") prompt = "Translate into English";
  options.push([prompt, selected.meaning]);
  return options;
}
