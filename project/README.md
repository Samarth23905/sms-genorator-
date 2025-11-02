# Student Attendance SMS Notifier

Small Flask app to upload a CSV/Excel of students, mark attendance, and send SMS to parents of absent students using Twilio.

Features
- Upload CSV or Excel (columns: USN, NAME, PARENTS_PHONE_NO)
- Display students with Present/Absent radio buttons
- Submit attendance and send SMS to absent students' parents

Setup

1. Create a Python virtual environment and activate it (Windows PowerShell):

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
```

2. Install dependencies:

```powershell
pip install -r requirements.txt
```

3. Set environment variables (Twilio credentials):

```powershell
$env:TWILIO_ACCOUNT_SID = "your_account_sid"; $env:TWILIO_AUTH_TOKEN = "your_auth_token"; $env:TWILIO_FROM_NUMBER = "+1234567890"
```

4. Run the app:

```powershell
python app.py
```

Open http://127.0.0.1:5000 in your browser.

Notes
- For testing SMS without sending real messages, use Twilio test credentials or mock the Twilio client.
- The app expects phone numbers in E.164 format (e.g., +919999888777). You can modify formatting in `app.py`.
