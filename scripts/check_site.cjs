// Run with node --test scripts/check_site.cjs. The static site uses classic defer scripts.
const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const vm = require("node:vm");
const script = fs.readFileSync(require.resolve("../docs/samples.js"), "utf8");
const { readings, matchSample, sampleQuestions } = vm.runInNewContext(
  script + "\n({ readings, matchSample, sampleQuestions })"
);

for (const [example, reading] of Object.entries(readings)) {
  test(example + " keeps word and sentence answers separate", () => {
    for (const sentence of reading.sentences) {
      const selection = sentence.text.replace(/[.?]$/, "").replace(/ /g, "\n ");
      assert.equal(matchSample(reading, selection), sentence);
      const full = sampleQuestions(sentence, example);
      assert.ok(full.some(([q, a]) => q === sentence.question && a === sentence.answer));
      for (const word of sentence.words) {
        assert.ok(sentence.text.includes(word.text));
        const selected = matchSample(reading, word.text);
        assert.equal(selected, word);
        const options = sampleQuestions(selected, example);
        assert.ok(options.some(([q, a]) => q === word.question && a === word.answer));
        assert.ok(!options.some(([q, a]) => q === sentence.question || a === sentence.answer));
      }
    }
  });
}

test("fragments never inherit the surrounding passage", () => {
  for (const text of ["a narrow causeway", "narrow", "the mainland. By dusk", "causewa", ""]) {
    const selected = matchSample(readings.explain, text);
    assert.equal(selected, null);
    assert.equal(sampleQuestions(selected, "explain").length, 0);
  }
});

test("a whole passage can be paraphrased without guessing which sentence was meant", () => {
  const { sentences } = readings.ask;
  const selected = matchSample(readings.ask, sentences.map(s => s.text).join(" "));
  assert.equal(selected.meaning, sentences.map(s => s.meaning).join(" "));
  assert.equal(sampleQuestions(selected, "ask").length, 1);
});
