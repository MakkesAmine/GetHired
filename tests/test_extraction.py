"""Skill extraction and linking, with small stand-ins for the two models."""

from typing import ClassVar

import numpy as np
import pytest

from core.extraction import SkillFinder, SkillIndex, SkillLinker, split_list, split_units

ENTRIES = [
    {"key": "esco:js", "title": "JavaScript", "names": ["JavaScript"]},
    {
        "key": "esco:pm",
        "title": "project management",
        "names": ["project management", "gestion de projet"],
    },
    {"key": "esco:py", "title": "Python (computer programming)", "names": ["Python"]},
]


class FakeEmbedder:
    """Texts that mean the same get close vectors."""

    VECTORS: ClassVar[dict] = {
        "javascript": [1.0, 0.0, 0.0],
        "js": [0.95, 0.31, 0.0],
        "project management": [0.0, 1.0, 0.0],
        "gestion de projet": [0.0, 1.0, 0.0],
        "python": [0.6, 0.0, 0.8],
    }

    def __call__(self, texts):
        vectors = np.array(
            [self.VECTORS.get(text.lower(), [-0.6, -0.6, -0.52]) for text in texts],
            dtype=np.float32,
        )
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def fake_tagger(sentences):
    """Marks the words "Python", "cooking" and "JS"."""
    wanted = {"python", "cooking", "js"}
    return [
        [(i, i + 1) for i, word in enumerate(words) if word.lower() in wanted]
        for words in sentences
    ]


@pytest.fixture
def linker():
    index = SkillIndex.build(ENTRIES, FakeEmbedder())
    return SkillLinker(index, FakeEmbedder(), threshold=0.9)


def test_cuts_lines_bullets_and_sentences():
    text = "• Built dashboards. Trained new colleagues\nPython; SQL | Docker\n\n"

    assert split_units(text) == [
        "Built dashboards.",
        "Trained new colleagues",
        "Python",
        "SQL",
        "Docker",
    ]


def test_cuts_a_very_long_line_into_windows():
    text = " ".join(f"word{i}" for i in range(150))

    assert [len(unit.split()) for unit in split_units(text)] == [60, 60, 30]


def test_reads_the_items_of_a_skills_list():
    text = "Languages: Python, SQL\n• Project management; Docker\nI like working in a team that ships"

    assert split_list(text) == ["Python", "SQL", "Project management", "Docker"]


def test_links_a_known_name_without_the_model(linker):
    [skill] = linker.link(["Gestion de Projet"])

    assert (skill.key, skill.title, skill.score) == ("esco:pm", "project management", 1.0)


def test_the_skill_of_that_name_wins_over_one_that_merely_lists_it():
    entries = [
        {"key": "esco:db", "title": "database systems", "names": ["database systems", "SQL"]},
        {"key": "esco:sql", "title": "SQL", "names": ["SQL"]},
    ]
    linker = SkillLinker(SkillIndex.build(entries, FakeEmbedder()), FakeEmbedder(), threshold=0.9)

    assert linker.link(["sql"])[0].key == "esco:sql"


def test_a_language_level_is_not_a_skill(linker):
    finder = SkillFinder(fake_tagger, linker)

    skills = finder.find("", listed="JavaScript, B2, C1+, a1")

    assert [skill.key for skill in skills] == ["esco:js"]


def test_links_a_close_wording_by_meaning(linker):
    [skill] = linker.link(["JS"])

    assert skill.key == "esco:js"
    assert 0.9 < skill.score < 1.0
    assert skill.mention == "JS"


def test_leaves_unrecognised_what_is_not_close_enough(linker):
    [skill] = linker.link(["underwater basket weaving"])

    assert skill.key is None
    assert skill.title == "underwater basket weaving"


def test_known_tools_missing_from_esco_have_their_own_entry(linker):
    skills = linker.link(["docker", "k8s", "Amazon Web Services"])

    assert [(skill.key, skill.title) for skill in skills] == [
        ("tool:docker", "Docker"),
        ("tool:kubernetes", "Kubernetes"),
        ("tool:aws", "AWS"),
    ]


def test_finds_what_the_model_tags_and_the_tools_it_misses(linker):
    finder = SkillFinder(fake_tagger, linker)

    skills = finder.find("Cooking for events\nDeployed with Docker and k8s, in Python")

    assert [skill.title for skill in skills] == [
        "Cooking",
        "Python (computer programming)",
        "Docker",
        "Kubernetes",
    ]


def test_counts_each_skill_once(linker):
    finder = SkillFinder(fake_tagger, linker)

    skills = finder.find("Python\nPYTHON scripts\nJS and JavaScript")

    assert [skill.key for skill in skills] == ["esco:py", "esco:js"]


def test_the_items_of_a_skills_list_are_skills_even_if_the_model_misses_them(linker):
    finder = SkillFinder(fake_tagger, linker)

    skills = finder.find("", listed="Gestion de projet, JavaScript")

    assert [skill.key for skill in skills] == ["esco:pm", "esco:js"]


def test_ordinary_words_are_not_taken_for_tools(linker):
    finder = SkillFinder(fake_tagger, linker)

    assert finder.find("I excel in teams and react quickly") == []


def test_the_index_is_the_same_after_saving(tmp_path, linker):
    linker.index.save(tmp_path)

    reloaded = SkillLinker(SkillIndex.load(tmp_path), FakeEmbedder(), threshold=0.9)

    assert [s.key for s in reloaded.link(["JS", "python"])] == ["esco:js", "esco:py"]


def test_a_technical_name_inside_a_phrase_is_found_even_when_the_model_marks_the_phrase(linker):
    # In French offers the model often marks "automatiser en Python" as one unknown skill: the name
    # inside it is what the person must have.
    finder = SkillFinder(lambda sentences: [[(0, len(words))] for words in sentences], linker)

    keys = {skill.key for skill in finder.find("automatiser des traitements en Python et en JavaScript")}

    assert {"esco:py", "esco:js"} <= keys


def test_a_word_that_only_looks_like_a_technical_name_is_not_one(linker):
    finder = SkillFinder(lambda sentences: [[] for _ in sentences], linker)

    assert finder.find("Javas and pythons live in the garden") == []


def _whole_table(index, queries):
    """The straightforward search: every score at once, the first best name on a tie."""
    similarity = queries.astype(np.float32) @ index.vectors.astype(np.float32).T
    best = similarity.argmax(axis=1)
    return [(int(index.owners[n]), float(similarity[row, n])) for row, n in enumerate(best)]


def test_searching_part_by_part_gives_the_answer_of_searching_the_whole_table(monkeypatch):
    rng = np.random.default_rng(3)
    entries = [{"key": f"k{i}", "title": f"t{i}", "names": [f"a{i}", f"b{i}", f"c{i}"]} for i in range(40)]
    vectors = rng.standard_normal((120, 8)).astype(np.float32)
    vectors[77] = vectors[5]  # the same name twice: on a tie, the first one wins
    index = SkillIndex(entries, vectors)
    queries = np.vstack([rng.standard_normal((30, 8)), vectors[[5, 77, 119, 0]]]).astype(np.float32)

    monkeypatch.setattr(SkillIndex, "PART", 7)  # parts of 7 rows: many borders to cross

    found = index.nearest(queries)

    for (owner, score), (want_owner, want_score) in zip(found, _whole_table(index, queries), strict=True):
        assert owner == want_owner
        assert score == pytest.approx(want_score, abs=1e-6)


def test_a_loaded_index_keeps_its_vectors_in_half_precision_without_copying_them(tmp_path):
    entries = [{"key": "esco:js", "title": "JavaScript", "names": ["JavaScript"]}]
    SkillIndex(entries, np.array([[1.0, 0.0, 0.0]], dtype=np.float32)).save(tmp_path)

    loaded = SkillIndex.load(tmp_path)

    assert loaded.vectors.dtype == np.float16
    assert isinstance(loaded.vectors, np.memmap)  # read from the disk when needed, not held in memory
    assert loaded.nearest(np.array([[1.0, 0.0, 0.0]], dtype=np.float32))[0][0] == 0
