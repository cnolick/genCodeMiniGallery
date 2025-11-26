"""
Веб-сервер для мини-приложения статистики
"""
import os
from flask import Flask, request, jsonify, send_from_directory
from billing import BillingManager
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__, static_folder='webapp/static')

# Инициализация биллинга
billing = BillingManager(db_path=os.getenv("BILLING_DB_PATH", "data/billing.db"))


@app.route('/')
def index():
    """Главная страница веб-приложения"""
    return send_from_directory('webapp/static', 'index.html')


@app.route('/api/stats')
def get_stats():
    """API endpoint для получения статистики пользователя"""
    user_id = request.args.get('user_id', type=int)
    
    if not user_id:
        return jsonify({'error': 'user_id не указан'}), 400
    
    try:
        stats = billing.get_user_stats(user_id)
        return jsonify(stats)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    port = int(os.getenv('WEBAPP_PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)



