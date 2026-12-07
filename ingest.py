import csv
from pathlib import Path

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.models import EquipmentCategory, EquipmentType, EquipmentUnit, Laboratory, StudyProgram

DATA = Path(__file__).parent / "data"


def rows(filename):
    with (DATA / filename).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def main():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        for row in rows("laboratories.csv"):
            if not db.scalar(select(Laboratory).where(Laboratory.name == row["name"])):
                db.add(Laboratory(name=row["name"], location=row["location"]))
        for row in rows("study_programs.csv"):
            if not db.scalar(select(StudyProgram).where(StudyProgram.name == row["name"])):
                db.add(StudyProgram(name=row["name"], degree_level=row["degree_level"]))
        db.commit()

        for row in rows("equipment.csv"):
            category = db.scalar(select(EquipmentCategory).where(EquipmentCategory.name == row["category"]))
            if not category:
                category = EquipmentCategory(name=row["category"])
                db.add(category)
                db.flush()
            equipment_type = db.scalar(select(EquipmentType).where(EquipmentType.model_number == row["model_number"]))
            if not equipment_type:
                equipment_type = EquipmentType(category_id=category.category_id, name=row["name"],
                    manufacturer=row["manufacturer"], model_number=row["model_number"],
                    default_loan_days=int(row["default_loan_days"]))
                db.add(equipment_type)
                db.flush()
            lab = db.scalar(select(Laboratory).where(Laboratory.name == row["laboratory"]))
            if not lab:
                raise ValueError(f"Unknown laboratory: {row['laboratory']}")
            if not db.scalar(select(EquipmentUnit).where(
                EquipmentUnit.type_id == equipment_type.type_id,
                EquipmentUnit.storage_location == row["storage_location"])):
                db.add(EquipmentUnit(type_id=equipment_type.type_id, laboratory_id=lab.laboratory_id,
                                     storage_location=row["storage_location"]))
        db.commit()
        print("Sample data imported.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
