"""File themes: the grouping itself, on made-up vectors."""
import itertools
from types import SimpleNamespace

import numpy as np
import pytest

from syami.application import themes


def unit(a):
    return a / np.linalg.norm(a, axis=-1, keepdims=True)


def blobs(centres, per, spread, seed=0, dims=64):
    rng = np.random.default_rng(seed)
    middle = unit(rng.normal(size=(centres, dims)))
    return unit(np.repeat(middle, per, axis=0) + rng.normal(size=(centres * per, dims)) * spread).astype("f4")


def slow_average_link(vectors, least):
    groups = [[i] for i in range(len(vectors))]
    alike = vectors @ vectors.T
    while len(groups) > 1:
        (a, b), best = max((((a, b), alike[np.ix_(groups[a], groups[b])].mean())
                            for a, b in itertools.combinations(range(len(groups)), 2)), key=lambda x: x[1])
        if best < least:
            break
        groups[a] += groups.pop(b)
    return groups


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("least", [0.2, 0.45, 0.7])
def test_the_fast_clustering_equals_the_plain_definition(seed, least):
    vectors = blobs(5, 7, 0.12, seed)
    fast = {frozenset(g) for g in themes.average_link(vectors, least)}
    assert fast == {frozenset(g) for g in slow_average_link(vectors, least)}


def test_identical_vectors_do_not_loop_forever():
    vectors = np.tile(unit(np.ones((1, 8))), (20, 1)).astype("f4")
    assert [sorted(g) for g in themes.average_link(vectors, 0.45)] == [list(range(20))]


def test_clear_groups_are_found_and_noise_gives_none():
    found = themes.stable_groups(blobs(6, 10, 0.05))
    assert sorted(sorted(g) for g in found) == [list(range(i * 10, i * 10 + 10)) for i in range(6)]
    noise = unit(np.random.default_rng(1).normal(size=(120, 384))).astype("f4")
    assert themes.stable_groups(noise) == []


def test_a_group_that_is_most_of_the_workspace_is_not_a_theme():
    assert themes.stable_groups(blobs(1, 40, 0.05)) == []


@pytest.mark.parametrize("answer, label", [("Drone navigation", "Drone navigation"), ('"Rent and bills".', "Rent and bills"),
                                           ("", None), ("Sure! Here is a label for these many different files", None),
                                           ("One\nTwo", None)])
def test_only_a_short_label_is_taken_and_only_names_are_sent(answer, label):
    asked = []

    def chat(messages, **options):
        asked.append(messages)
        return SimpleNamespace(content=answer)

    assert themes.name_from_filenames(chat, ["a.txt", "b\n.txt"]) == label
    assert asked[0][1]["content"] == "File names: a.txt; b .txt"
