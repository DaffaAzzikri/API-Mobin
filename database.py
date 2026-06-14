import psycopg2

DB_CONFIG = {
    "host": "localhost",
    "database": "postgres",
    "user": "postgres",
    "password": "daffagt12",
    "port": "5432",
}

conn = None


def get_connection():
    global conn
    if conn is None or conn.closed:
        conn = psycopg2.connect(**DB_CONFIG)
        conn.autocommit = False
    return conn