from app import app, start_timer

if __name__ == '__main__':
    start_timer()
    app.run(host='127.0.0.1', port=5000, use_reloader=False)
