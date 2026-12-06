import pytest

from app.service.rag import embedding_service as es


class Vector(list):
    def tolist(self):
        return list(self)


class FakeModel:
    """Stands in for fastembed. The vector is [len(text)], so order is checkable."""

    def __init__(self):
        self.calls = []          # (documents, batch_size) per embed() call

    def embed(self, documents, batch_size=256):
        documents = list(documents)
        self.calls.append((documents, batch_size))
        for doc in documents:
            yield Vector([float(len(doc))])


@pytest.fixture
def model(monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(es, "_get_model", lambda: fake)
    monkeypatch.setattr(es, "MAX_CHARS", 50)
    monkeypatch.setattr(es, "BATCH_SIZE", 4)
    monkeypatch.setattr(es, "SLICE_SIZE", 5)
    return fake


def test_empty_list_returns_empty_list(model):
    assert es.generate_embeddings([]) == []
    assert model.calls == []


@pytest.mark.parametrize("bad", ["", "   ", "\n\n"])
def test_blank_text_is_rejected(model, bad):
    with pytest.raises(ValueError):
        es.generate_embedding(bad)
    with pytest.raises(ValueError):
        es.generate_embeddings(["ok", bad])


def test_results_keep_the_original_order(model):
    texts = ["x" * 30, "y" * 5, "z" * 20, "w" * 10]       # deliberately unsorted
    vectors = es.generate_embeddings(texts)
    assert [v[0] for v in vectors] == [30.0, 5.0, 20.0, 10.0]


def test_long_text_is_truncated_before_embedding(model):
    es.generate_embeddings(["a" * 5000])
    sent = model.calls[0][0][0]
    assert len(sent) == 50


def test_query_is_truncated_too(model):
    vector = es.generate_embedding("q" * 5000)
    assert vector == [50.0]


def test_model_is_called_in_small_slices_with_the_configured_batch_size(model):
    es.generate_embeddings(["t" * (i + 1) for i in range(12)])
    assert all(len(docs) <= 5 for docs, _ in model.calls)        # SLICE_SIZE
    assert {batch for _, batch in model.calls} == {4}            # BATCH_SIZE
    assert sum(len(docs) for docs, _ in model.calls) == 12


def test_short_texts_are_batched_apart_from_long_ones(model):
    texts = ["s" * 3] * 5 + ["l" * 45] * 5
    es.generate_embeddings(texts)
    first_slice = model.calls[0][0]
    assert all(len(doc) == 3 for doc in first_slice)             # no padding to the long ones


def test_progress_callback_reports_every_slice(model):
    seen = []
    es.generate_embeddings(["t"] * 12, on_progress=lambda done, total: seen.append((done, total)))
    assert seen == [(5, 12), (10, 12), (12, 12)]


def test_a_short_return_from_the_model_is_an_error(monkeypatch):
    class Broken:
        def embed(self, documents, batch_size=256):
            return iter([])            # yields nothing

    monkeypatch.setattr(es, "_get_model", lambda: Broken())
    with pytest.raises(RuntimeError):
        es.generate_embeddings(["abc"])