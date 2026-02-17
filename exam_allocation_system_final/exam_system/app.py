from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import os
import csv
import hashlib
from functools import wraps
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = 'swarn_exam_2026'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///exam_allocation.db'
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

db = SQLAlchemy(app)

# ========== DATABASE MODELS ==========

class Admin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Exam(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    date = db.Column(db.String(20), nullable=False)
    time = db.Column(db.String(20), nullable=False)
    total_rooms = db.Column(db.Integer, nullable=False)
    benches_per_room = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), default='active')

class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    hall_ticket = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    branch = db.Column(db.String(50), nullable=False)
    semester = db.Column(db.Integer, nullable=False)
    exam_id = db.Column(db.Integer, db.ForeignKey('exam.id'))
    room_no = db.Column(db.String(20))
    bench_no = db.Column(db.String(20))
    side = db.Column(db.String(10))
    status = db.Column(db.String(20), default='active')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

# ========== AUTH DECORATOR ==========

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'admin_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# ========== ROUTES ==========

@app.route('/')
def index():
    if 'admin_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        data = request.json
        username = data.get('username')
        password = data.get('password')

        admin = Admin.query.filter_by(username=username).first()
        if admin:
            pwd_hash = hashlib.sha256(password.encode()).hexdigest()
            if admin.password_hash == pwd_hash:
                session['admin_id'] = admin.id
                session['admin_name'] = admin.username
                return jsonify({'success': True, 'message': 'Login successful'})

        return jsonify({'success': False, 'message': 'Invalid credentials'}), 401

    return render_template('login.html')

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ========== API ENDPOINTS ==========

@app.route('/api/exams', methods=['GET', 'POST'])
@login_required
def exams():
    if request.method == 'POST':
        data = request.json
        exam = Exam(
            name=data['exam_name'],
            date=data['date'],
            time=data['time'],
            total_rooms=int(data['total_rooms']),
            benches_per_room=int(data['benches_per_room'])
        )
        db.session.add(exam)
        db.session.commit()
        return jsonify({'success': True, 'exam_id': exam.id})

    exams_list = Exam.query.all()
    return jsonify([{
        'id': e.id,
        'name': e.name,
        'date': e.date,
        'time': e.time,
        'total_rooms': e.total_rooms,
        'benches_per_room': e.benches_per_room
    } for e in exams_list])

@app.route('/api/students/upload/<int:exam_id>', methods=['POST'])
@login_required
def upload_students(exam_id):
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': 'No file'}), 400

    file = request.files['file']
    if not file.filename.endswith('.csv'):
        return jsonify({'success': False, 'message': 'CSV only'}), 400

    try:
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        students_added = 0
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                student = Student(
                    hall_ticket=row['Hall Ticket'].strip(),
                    name=row['Name'].strip(),
                    branch=row['Branch'].strip(),
                    semester=int(row['Semester']),
                    exam_id=exam_id
                )
                db.session.add(student)
                students_added += 1

        db.session.commit()
        return jsonify({'success': True, 'students_added': students_added})

    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/students/<int:exam_id>')
@login_required
def get_students(exam_id):
    students = Student.query.filter_by(exam_id=exam_id).all()
    return jsonify([{
        'id': s.id,
        'hall_ticket': s.hall_ticket,
        'name': s.name,
        'branch': s.branch,
        'semester': s.semester,
        'room': s.room_no or '-',
        'bench': s.bench_no or '-',
        'side': s.side or '-'
    } for s in students])

@app.route('/api/delete-student/<int:student_id>', methods=['DELETE'])
@login_required
def delete_student(student_id):
    student = Student.query.get(student_id)
    if student:
        db.session.delete(student)
        db.session.commit()
        return jsonify({'success': True})
    return jsonify({'success': False}), 404

@app.route('/api/allocate/<int:exam_id>', methods=['POST'])
@login_required
def allocate(exam_id):
    exam = Exam.query.get(exam_id)
    students = Student.query.filter_by(exam_id=exam_id).all()

    if not exam or not students:
        return jsonify({'success': False, 'message': 'No data'}), 400

    # Group by branch
    branches = {}
    for student in students:
        if student.branch not in branches:
            branches[student.branch] = []
        branches[student.branch].append(student)

    branch_list = list(branches.keys())
    current_room = 1
    current_bench = 1
    allocation = []

    for idx, student in enumerate(students):
        room = current_room
        bench = current_bench
        side = 'Left' if idx % 2 == 0 else 'Right'

        student.room_no = f"Room {room}"
        student.bench_no = f"Bench {bench}"
        student.side = side

        allocation.append({
            'hall_ticket': student.hall_ticket,
            'name': student.name,
            'branch': student.branch,
            'room': f"Room {room}",
            'bench': f"Bench {bench}",
            'side': side
        })

        if idx % 2 == 1:
            current_bench += 1
            if current_bench > exam.benches_per_room:
                current_bench = 1
                current_room += 1

    db.session.commit()
    return jsonify({'success': True, 'allocation': allocation})

@app.route('/api/reports/<int:exam_id>')
@login_required
def get_report(exam_id):
    exam = Exam.query.get(exam_id)
    students = Student.query.filter_by(exam_id=exam_id).all()

    rooms = {}
    for student in students:
        if student.room_no not in rooms:
            rooms[student.room_no] = []
        rooms[student.room_no].append({
            'hall_ticket': student.hall_ticket,
            'name': student.name,
            'branch': student.branch,
            'bench': student.bench_no,
            'side': student.side
        })

    branches = {}
    for student in students:
        if student.branch not in branches:
            branches[student.branch] = []
        branches[student.branch].append({
            'hall_ticket': student.hall_ticket,
            'name': student.name,
            'room': student.room_no,
            'bench': student.bench_no,
            'side': student.side
        })

    return jsonify({
        'exam': {'name': exam.name, 'date': exam.date, 'time': exam.time},
        'total_students': len(students),
        'rooms': rooms,
        'branches': branches
    })

@app.route('/api/change-password', methods=['POST'])
@login_required
def change_password():
    data = request.json
    admin = Admin.query.get(session['admin_id'])

    old_hash = hashlib.sha256(data['old_password'].encode()).hexdigest()
    if admin.password_hash != old_hash:
        return jsonify({'success': False, 'message': 'Old password incorrect'}), 401

    new_hash = hashlib.sha256(data['new_password'].encode()).hexdigest()
    admin.password_hash = new_hash
    db.session.commit()

    return jsonify({'success': True, 'message': 'Password changed'})

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        if not Admin.query.filter_by(username='SWRN').first():
            admin = Admin(
                username='SWRN',
                password_hash=hashlib.sha256('SWRN@123'.encode()).hexdigest()
            )
            db.session.add(admin)
            db.session.commit()
            print("✅ Default admin created: SWRN / SWRN@123")

    app.run(debug=True, port=5000)
