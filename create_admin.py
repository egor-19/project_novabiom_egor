from werkzeug.security import generate_password_hash
from getpass import getpass
from datetime import datetime, timedelta, timezone
import sqlite3
import re


db = sqlite3.connect('novabiom.db')
db.execute("PRAGMA foreign_keys = ON")
c = db.cursor()

c.execute("""
    SELECT id FROM users
    WHERE role = ?""", ('admin',))
row = c.fetchall()
if row :
    print('нельзя создать нового администратора')
else:
    email = input().strip().lower()
    if len(email)>254  or not(re.fullmatch(r"[^@\s]+@[^@.\s]+(?:\.[^@.\s]+)+", email)):
        print('почта не подходит по тз')
    else:
        full_name= input().strip()
        if len(full_name)>200 or len(full_name)<1:
            print('полное имя не соответсвует длине')
        else:
            password = getpass()
            if 8<=len(password) <=128 and re.search(r"[a-zA-Zа-яА-ЯёЁ]", password) and re.search(r"\d", password):
                password_hash = generate_password_hash(password)

                data = (email,full_name,password_hash,'admin',int(1),datetime.now(timezone(timedelta(hours=3))).isoformat(timespec="seconds"))

                c.execute("INSERT INTO users(email,full_name,password_hash,role,is_active,created_at) VALUES (?,?,?,?,?,?)", data)
            else:
                print( 'пароль не соответсвуте требованиям! Длина в диапазоне от 8 до 128, наличие по одной букве и цифре' )

db.commit()
db.close()