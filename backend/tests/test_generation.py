from backend.app.courses.service import QuizQuestionGen


def test_generated_quiz_schema_supports_sources_and_types():
    q = QuizQuestionGen(question_text="Why?", type="multiple_choice", options=["A", "B"],
        correct_answer="A", explanation="Evidence", topic="Topic", difficulty="easy", source_chunk_ids=["chunk-1"])
    assert q.source_chunk_ids == ["chunk-1"]
