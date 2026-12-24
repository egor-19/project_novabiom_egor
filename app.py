from flask import Flask, render_template,request,redirect, url_for, session
import sqlite3
import re
from datetime import datetime, timedelta, timezone
from werkzeug.security import check_password_hash,generate_password_hash
import os

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
@app.before_request
def check_login():  
    if request.endpoint in ['login']:
        return None
    elif session.get("user_id") is None:
        return redirect(url_for('login'))
    else:
        db = sqlite3.connect('novabiom.db')
        db.execute("PRAGMA foreign_keys = ON")
        c = db.cursor()
        
        c.execute("""SELECT is_active, role FROM USERS 
                WHERE id = ?""", (session['user_id'],))
        row = c.fetchone()
        db.close()
        if row is None or row[0] == 0:
            session.clear()
            return redirect(url_for('login'))
        else:
            session["role"] = row[1]
            if row[1] == 'operator' and request.endpoint in ['show_users','create_user','disconnect_user']:
                return  'Доступ запрещён',403


def days_in_status(status_changed_at, today):
    status_date = datetime.fromisoformat(status_changed_at).date()
    return (today - status_date).days

@app.route("/")
def print_first_text():
    return 'начальная страница!!!'

@app.route("/samples")
def show_samples():
    search_text = request.args.get("search", "").strip()
    db = sqlite3.connect('novabiom.db')
    db.execute("PRAGMA foreign_keys = ON")
    c = db.cursor()
    c.execute('SELECT serial_number,client_name,status,id,status_changed_at FROM samples')
    data = c.fetchall()
    if search_text:
        lst = []
        for i in data:
            if search_text.casefold() in i[0].casefold() or search_text.casefold() in i[1].casefold():
                lst.append(i)
        data = lst
    db.commit()
    db.close()

    today = datetime.now(timezone(timedelta(hours=3))).date()
    samples = []

    for serial_number, client_name, status, sample_id, status_changed_at in data:
        days = days_in_status(status_changed_at, today)
        samples.append((serial_number, client_name, status, sample_id, days))

    return render_template("sample_list.html",samples=samples,search_text=search_text,
    )


@app.route("/samples/new",methods=["GET", "POST"])
def create_sample():
    text_error_serial_number = ''
    text_error_client_name = ''
    serial_number = ''
    client_name = ''
    sample_created = False
    if request.method == "POST":

        #серийный номер. Обработка
        serial_number = request.form.get("serial_number","").strip()
        if len(serial_number)>64 or len(serial_number)<1:
            text_error_serial_number = "Поле неправильной длины! Должно быть от 1 до 64 включительно"
        elif  re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", serial_number):
            serial_number = serial_number.upper()
        else:
            text_error_serial_number = """Номер не подходит по критериям. Должно 
            начинаться с латинским букв и содержать цифпы с латинскими буквами"""

        #имя клиента. Обработка
        client_name = request.form.get("client_name","").strip()
        if len(client_name)<1 or len(client_name)>200:
            text_error_client_name = "Поле неправильной длины! Должно быть от 1 до 200 включительно"

        if len(text_error_client_name+text_error_serial_number) == 0:
            moscow_time = timezone(timedelta(hours=3))
            now = datetime.now(moscow_time).isoformat(timespec="seconds")

            db = sqlite3.connect('novabiom.db')
            db.execute("PRAGMA foreign_keys = ON")
            c = db.cursor()

            c.execute("""
            INSERT INTO samples (serial_number,client_name, status, created_at,status_changed_at)
            VALUES (?,?,?,?,?) ON CONFLICT(serial_number) DO NOTHING""", 
            (serial_number,client_name,"issued",now,now)
            )

            if c.rowcount == 0:
                text_error_serial_number = 'Номер уже есть в базе! Нельзя добавить. Попобуйте новый'
            else:
                sample_id = c.lastrowid
                c.execute ("""
                INSERT INTO status_events (sample_id , to_status, created_at)
                VALUES (?,?,?)""", (sample_id, "issued",now))
                sample_created = True
                
            db.commit()
            db.close()
            if sample_created:
                return redirect(url_for("show_card_sample",id = sample_id))


    return render_template("samples_new.html",text_error_1=text_error_serial_number,
                           text_error_2 = text_error_client_name,saved_serial_number = 
                           serial_number,saved_client_name =client_name)


@app.route("/samples/<int:id>",methods=["GET", "POST"])
def show_card_sample(id):
    db = sqlite3.connect('novabiom.db')
    db.execute("PRAGMA foreign_keys = ON")
    c = db.cursor()

    c.execute("""
    SELECT serial_number, client_name, status,hold_status , status_changed_at
    FROM samples
    WHERE id = ?""", (id,))
    row = c.fetchone()

    c.execute("""SELECT from_status,to_status,created_at,comment FROM status_events
    WHERE sample_id = ? ORDER BY created_at DESC, id DESC""",(id,))
    history = c.fetchall()
    status_changed = False
    comment_user_problem = '' 
    comment_user = ''
    

    try:
        if request.method == "POST":
            change = request.form.get("next_status")
            action = request.form.get('action') 
            comment_user = request.form.get('comment','').strip()
            if row:
                now = datetime.now( timezone(timedelta(hours=3))).isoformat(timespec="seconds")
                if action == 'resolve_problem':
                    if len(comment_user)>500:
                        comment_user_problem = 'Комментарий должен быть 500 символов и меньше'
                    elif row[2] == 'problem' and row[3] in ['issued','received','questionnaire_done','in_lab','report_ready']:
                        c.execute(""" UPDATE samples SET status_changed_at = ?,status = ?,hold_status = NULL
                        WHERE id = ? AND hold_status = ? AND status = ?""", (now,row[3], id,row[3],row[2]))
                        if c.rowcount == 1:
                            c.execute("""INSERT INTO status_events (sample_id, from_status, to_status, created_at,comment)
                                VALUES (?,?,?,?,?)""", (id,row[2],row[3],now,comment_user))
                            status_changed = True
                            
                elif change == 'problem':
                    comment_problem = request.form.get("comment","").strip()
                    if row[2] in ['issued','received','questionnaire_done','in_lab','report_ready']:
                        if len(comment_problem)>=1 and len(comment_problem)<=500 :
                            print("можно сохранить проблему")
                            c.execute("""UPDATE samples 
                            SET status = ?, status_changed_at = ?,hold_status=?
                            WHERE id = ? AND status = ?""", (change,now,row[2],id,row[2]))
                            if c.rowcount == 1:
                                c.execute("""INSERT INTO status_events (sample_id, from_status, to_status, created_at, comment)
                                    VALUES (?,?,?,?,?)""", (id,row[2],change,now,comment_problem))
                                status_changed = True
                        else:
                            comment_user_problem = 'Введите комментарий длиной от 1 до 500 символов'
                            

                else:
                    if len(comment_user) > 500:
                        comment_user_problem = 'Комментарий должен быть 500 символов и меньше'
                    else:
                        if ( row[2]=='issued' and change=='received' or
                            row[2]=='received' and change=='questionnaire_done'or 
                            row[2] == 'questionnaire_done' and change == 'in_lab' or
                            row[2] == 'in_lab' and change == 'report_ready' or 
                            row[2] == 'report_ready' and change == 'sent' ) :
                            c.execute("""UPDATE samples SET status = ?,status_changed_at = ?
                                        WHERE id = ? AND status = ?""",
                                    (change,now,id,row[2]))

                            if c.rowcount == 1:
                                c.execute(""" INSERT INTO status_events (sample_id,from_status,to_status,created_at,comment)
                                VALUES (?,?,?,?,?) """,
                                (id,row[2],change,now,comment_user))
                                status_changed = True

        db.commit()    
    except sqlite3.Error:
        db.rollback()
        return "Не удалось сохранить переход.", 500
    finally:
        db.close()
    
    crossing_error = ''
    if request.method == "POST" and row is not None and not status_changed and not comment_user_problem:
        crossing_error = 'Этот переход недоступен для текущего статуса набора.'

    if status_changed:
        return redirect(url_for("show_card_sample",id = id))

    elif row is None:
        return render_template("sample_card.html", text_error = 'номера нет в базе. ' 
                               'Невозможно показать данные'),404
    else:
        now = datetime.now( timezone(timedelta(hours=3)))
        delta_time = days_in_status(row[4], now.date())
        return render_template("sample_card.html",serial_number = row[0] , client_name = row[1],
                                status = row[2],history = history,comment_user_problem = comment_user_problem,
                                comment = comment_user, delta_time = delta_time, crossing_error = crossing_error  )


@app.route("/login",methods = ['GET','POST'])
def login():
    error_login = ''
    if request.method == 'POST':
        email = request.form.get("email_html","").strip().lower()
        password = request.form.get("password_html","")

        db = sqlite3.connect('novabiom.db')
        db.execute("PRAGMA foreign_keys = ON")
        c = db.cursor()

        c.execute("""
            SELECT id,password_hash,role,is_active FROM users
            WHERE email = ?""", (email,))
        row = c.fetchone()

        db.close()
        if row and row[3]==1 and check_password_hash(row[1], password):
            session.clear()
            session['user_id'] = row[0]
            return redirect(url_for("show_samples"))

        else:
            error_login = 'Неверная почта или пароль'
    return render_template("login.html", error_html = error_login)

@app.route("/logout",methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/users", methods = ["GET","POST"])
def show_users():

    db = sqlite3.connect('novabiom.db')
    db.execute("PRAGMA foreign_keys = ON")
    c = db.cursor()
    
    if request.method == "POST":
        user_id = request.form.get("user_id")
        action = request.form.get("action")
        if action == 'enable':
            is_active = 1
        elif action == "disable":
            c.execute("SELECT role, is_active from users WHERE  id = ?", (user_id,))
            row = c.fetchone()
            if row is None:
                db.close()
                return "Сотрудник не найден",404
            elif row[0] == 'admin' and row[1] == 1:
                c.execute("SELECT COUNT(id) from users WHERE is_active = 1 AND role = 'admin'")
                quantity = c.fetchone()
                if quantity[0] ==1:
                    db.close()
                    return "Нельзя отключить последнего активного администратора", 400
                
            is_active = 0
        else:
            db.close()
            return  'Доступ запрещён',400
        c.execute("UPDATE users SET is_active = ? WHERE id = ?", (is_active,user_id))
        db.commit()
        db.close()
        return redirect(url_for("show_users"))
    
    c.execute("SELECT id,email, full_name,role, is_active FROM users")
    data = c.fetchall()
    db.close()

    return render_template("users.html", users=data)

@app.route("/users/new", methods = ['GET','POST'])
def create_user():
    error_create_user = ''
    if request.method == 'POST':
        email = request.form.get("email","").strip().lower()
        full_name = request.form.get("full_name", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "") 
        if len(email)>254  or not(re.fullmatch(r"[^@\s]+@[^@.\s]+(?:\.[^@.\s]+)+", email)):
           error_create_user = 'почта не подходит по тз'
        elif len(full_name)>200 or len(full_name)<1: 
            error_create_user = 'полное имя не соответсвует длине'
        elif not(8<=len(password) <=128 and re.search(r"[a-zA-Zа-яА-ЯёЁ]", password) and re.search(r"\d", password)):
            error_create_user = 'пароль не соответсвуте требованиям! Длина в диапазоне от 8 до 128, наличие по одной букве и цифре' 
        elif role not in ['admin','operator']:
            error_create_user = 'в системе такой роли нет!'
        else:
            db = sqlite3.connect('novabiom.db')
            db.execute("PRAGMA foreign_keys = ON")
            c = db.cursor()
            c.execute("""
                SELECT COUNT(id) FROM users
                    WHERE email = ?""", (email,))
            row = c.fetchone()
            
            if row[0] >0:
                error_create_user = 'пользователь существует!'
                db.close() 
            else:
                c.execute("""INSERT INTO users(email,full_name,password_hash,role,is_active,created_at)
                  VALUES (?,?,?,?,?,?)""",(email,full_name,generate_password_hash(password),role,1,datetime.now( timezone(timedelta(hours=3))).isoformat(timespec="seconds")))
                db.commit()
                db.close() 
                return redirect(url_for('show_users'))
             

    return render_template("users_new.html", error_html = error_create_user)

if __name__ == "__main__":
    app.run()





