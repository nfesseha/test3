from getpass import getpass

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.models import Manager, User
from app.security import hash_password


def main():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.scalar(select(User).where(User.role == "manager")):
            print("A manager account already exists. Start the API with: uv run uvicorn app.main:app --reload")
            return

        print("First-time setup: create the first manager account.")
        email = input("Manager email: ").strip().lower()
        first_name = input("First name: ").strip()
        last_name = input("Last name: ").strip()
        employee_number = input("Employee number: ").strip()
        password = getpass("Password (at least 8 characters): ")
        confirm = getpass("Confirm password: ")

        if not all((email, first_name, last_name, employee_number)):
            raise ValueError("All fields are required.")
        if len(password) < 8 or password != confirm:
            raise ValueError("Passwords must match and contain at least 8 characters.")

        user = User(email=email, password_hash=hash_password(password), role="manager")
        db.add(user)
        db.flush()
        db.add(Manager(user_id=user.user_id, employee_number=employee_number,
                       first_name=first_name, last_name=last_name))
        db.commit()
        print("Manager created. You can now start the API.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
