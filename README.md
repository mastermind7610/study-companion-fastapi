# Study Companion

This project is a simple FastAPI app for studying Physics and Linear Algebra.

## Features

- Add textbook PDFs by upload or by local file path
- Extract text from PDFs for basic practice-question generation
- Log daily study sessions with topic, duration, score, notes, and weak areas
- View a lightweight dashboard with progress over the last 14 days
- Get a daily review list using a simple spaced-repetition schedule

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
- For very large textbooks, the app reads the first 30 pages to keep things simple and fast
