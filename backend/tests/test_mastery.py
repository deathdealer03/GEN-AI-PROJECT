from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend.app.database import Base
from backend.app.models import User, Mastery
from backend.app.progress.service import update_topic_mastery

def test_mastery_calculation():
    # Set up in-memory sqlite for testing
    engine = create_engine("sqlite:///:memory:")
    Session = sessionmaker(bind=engine)
    session = Session()
    Base.metadata.create_all(bind=engine)
    
    # Pre-populate test user
    user_id = "test-user-id"
    user = User(id=user_id, email="test@example.com")
    session.add(user)
    session.commit()
    
    # 1. Update from 0.0 with a score of 1.0 (100% correct quiz)
    score1 = update_topic_mastery(session, user_id, "Python Basics", 1.0)
    # mastery_new = 0.7 * 0.0 + 0.3 * 1.0 = 0.3
    assert score1 == 0.3
    
    # 2. Update again with a score of 0.5 (50% correct quiz)
    score2 = update_topic_mastery(session, user_id, "Python Basics", 0.5)
    # mastery_new = 0.7 * 0.3 + 0.3 * 0.5 = 0.21 + 0.15 = 0.36
    assert abs(score2 - 0.36) < 1e-5
    
    session.close()

def test_mastery_stays_bounded_and_uses_boundary_values():
    engine = create_engine("sqlite:///:memory:")
    Session = sessionmaker(bind=engine)
    session = Session()
    Base.metadata.create_all(bind=engine)
    session.add(User(id="bounds", email="bounds@example.com"))
    session.commit()
    assert update_topic_mastery(session, "bounds", "boundary", 0.0) == 0.0
    assert abs(update_topic_mastery(session, "bounds", "boundary", 1.0) - 0.3) < 1e-8
    session.close()
