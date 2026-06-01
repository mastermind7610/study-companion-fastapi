# Study Companion (Work in Progress)

This project is a simple FastAPI app for studying Physics and Linear Algebra.

## Current Features
- FastAPI backend
- Study session tracking
- PDF ingestion foundation
- Lightweight local storage


## Planned Features

- Practice-question generation
- Dashboard analytics
- Spaced repetition review queue
- Progress visualization

## Status

Early-stage educational project under active development.

## Run it

1. Activate your virtual environment if you use one.
2. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

3. Start the server:

   ```powershell
   uvicorn app.main:app --reload
   ```

4. Open `http://127.0.0.1:8000`

## Notes

- Data is stored in `app/data/study_companion.db`
- Uploaded PDFs are stored in `app/data/uploads`
-  PDF extraction currently limits processing to the first 30 pages for performance and simplicity

## Architecture

app/
├── static/
├── data/
└── main.py