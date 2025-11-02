import os
from flask import Flask, render_template, request, redirect, url_for, flash
import pandas as pd
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
import requests
import json

load_dotenv()

# Debug print to verify .env loading
print("Loaded Fast2SMS credentials:")
print(f"API_KEY: {'Set' if os.environ.get('FAST2SMS_API_KEY') else 'Not set'}")

# Runtime diagnostics
import sys
print(f"Python executable: {sys.executable}")

APP_ROOT = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(APP_ROOT, 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXT = {'csv', 'xls', 'xlsx'}

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.secret_key = os.environ.get('FLASK_SECRET', 'devkey')


# Fast2SMS setup
FAST2SMS_API_KEY = os.environ.get('FAST2SMS_API_KEY')
FAST2SMS_URL = "https://www.fast2sms.com/dev/bulkV2"
SMS_DISABLED = str(os.environ.get('SMS_DISABLED', '')).lower() in ('1', 'true', 'yes')
print(f"SMS_DISABLED raw env: {os.environ.get('SMS_DISABLED', None)!r} -> evaluated SMS_DISABLED: {SMS_DISABLED}")

def get_fast2sms_headers():
    """Get Fast2SMS API headers"""
    if not FAST2SMS_API_KEY:
        app.logger.error("Missing Fast2SMS API key")
        return None
    return {
        "authorization": FAST2SMS_API_KEY,
        "Content-Type": "application/json"
    }

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXT

def read_students(filepath):
    ext = filepath.rsplit('.', 1)[1].lower()
    if ext == 'csv':
        df = pd.read_csv(filepath, dtype=str)
    else:
        df = pd.read_excel(filepath, dtype=str)
    df = df.rename(columns={c: c.strip().upper() for c in df.columns})
    required = {'USN', 'NAME', 'PARENTS_PHONE_NO'}
    if not required.issubset(set(df.columns)):
        raise ValueError(f"File must contain columns: {', '.join(required)}")

    df = df[list(required)]
    df = df.fillna('')
    df['PARENTS_PHONE_NO'] = df['PARENTS_PHONE_NO'].astype(str)
    return df.to_dict(orient='records')

def validate_phone_number(number):
    """Validate Indian phone number format.
    
    Args:
        number (str): Phone number to validate
    
    Returns:
        tuple: (is_valid, formatted_number, error_message)
    """
    # Remove any whitespace, dots, dashes
    number = ''.join(filter(str.isdigit, str(number)))
    
    # Handle Indian numbers
    if len(number) == 10:  # Standard Indian mobile number
        return True, number, None
    elif len(number) == 12 and number.startswith('91'):  # Has country code
        return True, number[2:], None  # Remove 91 prefix
    elif number.startswith('+91'):  # Has + prefix
        return True, number[3:], None  # Remove +91 prefix
    else:
        return False, None, "Invalid phone number format. Must be 10 digits or include +91 country code"

def send_sms(to_number, message):
    """Send SMS using Fast2SMS API.
    
    Args:
        to_number (str): Destination phone number
        message (str): Message content
    
    Raises:
        RuntimeError: For configuration or validation errors
        Exception: For other SMS sending failures
    """
    # Validate phone number first
    is_valid, formatted_number, error = validate_phone_number(to_number)
    if not is_valid:
        raise RuntimeError(error or "Invalid phone number format")

    if SMS_DISABLED:
        app.logger.warning(f"[MOCK MODE] SMS not actually sent! Would have sent to {formatted_number}: {message}")
        class MockResp:
            request_id = 'MOCK_NO_ACTUAL_SMS_SENT'
            status = 'mock_mode'
        return MockResp()

    headers = get_fast2sms_headers()
    if not headers:
        raise RuntimeError("Fast2SMS API key not configured")

    payload = {
        "route": "v3",  # Use transactional SMS route
        "numbers": formatted_number,
        "message": message,
    }

    try:
        response = requests.post(FAST2SMS_URL, headers=headers, json=payload)
        result = response.json()
        
        if response.status_code != 200 or not result.get('return'):
            error_msg = result.get('message', 'Unknown error')
            raise RuntimeError(f'Fast2SMS API error: {error_msg}')

        class SMSResponse:
            def __init__(self, data):
                self.request_id = data.get('request_id', 'UNKNOWN')
                self.status = 'sent'
                
        return SMSResponse(result)
        
    except requests.RequestException as e:
        app.logger.exception('Error sending SMS')
        raise RuntimeError(f'Failed to send SMS: {str(e)}')
    except json.JSONDecodeError as e:
        app.logger.exception('Error parsing Fast2SMS response')
        raise RuntimeError('Invalid response from Fast2SMS API')
    except Exception as e:
        app.logger.exception('Unexpected error sending SMS')
        raise RuntimeError(f'Failed to send SMS: {str(e)}')

@app.route('/')
def index():
    return render_template('upload.html')

@app.route('/upload', methods=['POST'])
def upload():
    if 'file' not in request.files:
        flash('No file part')
        return redirect(url_for('index'))
    file = request.files['file']
    if file.filename == '':
        flash('No selected file')
        return redirect(url_for('index'))
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        save_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(save_path)
        try:
            students = read_students(save_path)
        except Exception as e:
            flash(str(e))
            return redirect(url_for('index'))
        return render_template('attendance.html', students=students)
    else:
        flash('Allowed file types: csv, xls, xlsx')
        return redirect(url_for('index'))

@app.route('/submit', methods=['POST'])
def submit():
    absentees = []
    students = []
    for key, val in request.form.items():
        if key.startswith('status_'):
            usn = key.split('status_')[1]
            students.append((usn, val))
    messages_sent = []
    errors = []
    for usn, status in students:
        if status == 'Absent':
            phone = request.form.get(f'phone_{usn}', '').strip()
            name = request.form.get(f'name_{usn}', '').strip()
            date = request.form.get('date', '')

            # Skip empty phone numbers
            if not phone:
                errors.append(f"No phone number provided for {name} (USN: {usn})")
                continue

            msg = f"Dear Parent, your child {name} (USN: {usn}) was absent on {date}."
            
            try:
                # This will validate phone number and send SMS
                result = send_sms(phone, msg)
                messages_sent.append({
                    'usn': usn,
                    'phone': phone,
                    'request_id': getattr(result, 'request_id', 'UNKNOWN')
                })
                app.logger.info(f"SMS sent to {phone} for {name} (USN: {usn})")
            except RuntimeError as e:
                # Known validation/config errors
                errors.append(f"Failed to send SMS for {name} (USN: {usn}): {str(e)}")
            except Exception as e:
                # Unexpected errors
                app.logger.exception(f"Unexpected error sending SMS to {phone}")
                errors.append(f"Unexpected error sending SMS for {name} (USN: {usn}). Please try again later.")

    return render_template('result.html', sent=messages_sent, errors=errors, mock_mode=SMS_DISABLED)

if __name__ == '__main__':
    app.run(debug=True)
