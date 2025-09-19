from flask import Flask, jsonify, request
from datetime import datetime, timedelta
import json
import os
import time
import requests
from typing import Dict, Any

app = Flask(__name__)

# Configuration
IS_VERCEL = os.environ.get('VERCEL') == '1'
ADD_URL = 'https://zix-gpl-panel.vercel.app/add/4110326817/C57B82655917CD722CD60A6E8BB481FBC68122D132454D0ADC9263971C4BCF6F'
REMOVE_URL = 'https://zix-gpl-panel.vercel.app/remove/4110326817/C57B82655917CD722CD60A6E8BB481FBC68122D132454D0ADC9263971C4BCF6F'

# In-memory storage (for Vercel compatibility)
uid_storage: Dict[str, Any] = {}

# Helper functions
def calculate_expiration_time(time_value, time_unit):
    current_time = datetime.now()
    time_value = int(time_value)
    
    time_units = {
        'seconds': timedelta(seconds=time_value),
        'minutes': timedelta(minutes=time_value),
        'hours': timedelta(hours=time_value),
        'days': timedelta(days=time_value),
        'months': timedelta(days=time_value * 30),
        'years': timedelta(days=time_value * 365)
    }
    
    if time_unit not in time_units:
        raise ValueError(f"Invalid time unit. Use: {', '.join(time_units.keys())}")
    
    return current_time + time_units[time_unit]

def format_time_remaining(remaining_time):
    return {
        'days': remaining_time.days,
        'hours': remaining_time.seconds // 3600,
        'minutes': (remaining_time.seconds % 3600) // 60,
        'seconds': remaining_time.seconds % 60
    }

def notify_external_server_add(uid):
    try:
        url = f"{ADD_URL}/{uid}"
        response = requests.get(url, timeout=10)
        return {
            'success': response.status_code == 200,
            'status_code': response.status_code,
            'message': response.text
        }
    except Exception as e:
        return {'success': False, 'error': str(e)}

def notify_external_server_remove(uid):
    try:
        url = f"{REMOVE_URL}/{uid}"
        response = requests.get(url, timeout=10)
        return {
            'success': response.status_code == 200,
            'status_code': response.status_code,
            'message': response.text
        }
    except Exception as e:
        return {'success': False, 'error': str(e)}

# API Routes
@app.route('/')
def home():
    return jsonify({
        'message': 'UID Management Server',
        'status': 'active',
        'deployment': 'Vercel' if IS_VERCEL else 'Local',
        'endpoints': {
            'add_uid': '/add_uid',
            'get_time': '/get_time/<uid>',
            'delete_uid': '/delete_uid/<uid>',
            'list_uids': '/list_uids',
            'health': '/health',
            'force_cleanup': '/force_cleanup'
        }
    })

@app.route('/add_uid', methods=['GET', 'POST'])
def add_uid():
    try:
        if request.method == 'GET':
            uid = request.args.get('uid')
            time_value = request.args.get('time')
            time_unit = request.args.get('type')
            permanent = request.args.get('permanent', 'false').lower() == 'true'
        else:
            data = request.get_json() or {}
            uid = data.get('uid')
            time_value = data.get('time')
            time_unit = data.get('type')
            permanent = data.get('permanent', False)

        if not uid:
            return jsonify({'error': 'UID is required'}), 400

        # Notify external server
        add_result = notify_external_server_add(uid)
        
        if not add_result['success']:
            return jsonify({
                'error': 'Failed to add UID to external server',
                'details': add_result
            }), 500

        # Calculate expiration time
        if permanent:
            expiration_str = 'permanent'
        else:
            if not time_value or not time_unit:
                return jsonify({'error': 'Time and type required for non-permanent UIDs'}), 400
            
            expiration_time = calculate_expiration_time(time_value, time_unit)
            expiration_str = expiration_time.strftime('%Y-%m-%d %H:%M:%S')

        # Store in memory
        uid_storage[uid] = expiration_str

        return jsonify({
            'success': True,
            'uid': uid,
            'expires_at': 'never' if permanent else expiration_str,
            'external_server': add_result,
            'message': 'UID added successfully',
            'storage_type': 'memory'
        })

    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        return jsonify({'error': f'Server error: {str(e)}'}), 500

@app.route('/get_time/<string:uid>')
def get_time(uid):
    try:
        if uid not in uid_storage:
            return jsonify({'error': 'UID not found'}), 404

        expiration_time = uid_storage[uid]
        
        if expiration_time == 'permanent':
            return jsonify({
                'uid': uid,
                'status': 'permanent',
                'expires_at': 'never'
            })

        expiration_datetime = datetime.strptime(expiration_time, '%Y-%m-%d %H:%M:%S')
        current_time = datetime.now()

        if current_time > expiration_datetime:
            return jsonify({
                'uid': uid,
                'status': 'expired',
                'expires_at': expiration_time
            })

        remaining_time = expiration_datetime - current_time
        time_remaining = format_time_remaining(remaining_time)

        return jsonify({
            'uid': uid,
            'status': 'active',
            'expires_at': expiration_time,
            'remaining_time': time_remaining
        })

    except Exception as e:
        return jsonify({'error': f'Server error: {str(e)}'}), 500

@app.route('/delete_uid/<string:uid>', methods=['DELETE', 'GET'])
def delete_uid(uid):
    try:
        if uid not in uid_storage:
            return jsonify({'error': 'UID not found'}), 404

        # Notify external server
        remove_result = notify_external_server_remove(uid)
        
        # Remove from memory
        del uid_storage[uid]

        return jsonify({
            'success': True,
            'uid': uid,
            'external_server': remove_result,
            'message': 'UID deleted successfully'
        })

    except Exception as e:
        return jsonify({'error': f'Server error: {str(e)}'}), 500

@app.route('/list_uids')
def list_uids():
    try:
        # Count statistics
        permanent_count = sum(1 for exp_time in uid_storage.values() if exp_time == 'permanent')
        expired_count = 0
        active_count = 0
        current_time = datetime.now()
        
        for exp_time in uid_storage.values():
            if exp_time != 'permanent':
                try:
                    exp_datetime = datetime.strptime(exp_time, '%Y-%m-%d %H:%M:%S')
                    if exp_datetime <= current_time:
                        expired_count += 1
                    else:
                        active_count += 1
                except:
                    continue
        
        return jsonify({
            'success': True,
            'total_uids': len(uid_storage),
            'permanent_uids': permanent_count,
            'active_uids': active_count,
            'expired_uids': expired_count,
            'uids': uid_storage,
            'storage_type': 'memory'
        })
    except Exception as e:
        return jsonify({'error': f'Server error: {str(e)}'}), 500

@app.route('/health')
def health():
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.now().isoformat(),
        'deployment': 'Vercel' if IS_VERCEL else 'Local',
        'total_uids': len(uid_storage),
        'storage_type': 'memory'
    })

@app.route('/force_cleanup', methods=['POST'])
def force_cleanup():
    try:
        current_time = datetime.now()
        results = []
        uids_to_remove = []
        
        for uid, exp_time in uid_storage.items():
            if exp_time != 'permanent':
                try:
                    exp_datetime = datetime.strptime(exp_time, '%Y-%m-%d %H:%M:%S')
                    if exp_datetime <= current_time:
                        remove_result = notify_external_server_remove(uid)
                        if remove_result['success']:
                            uids_to_remove.append(uid)
                            results.append({'uid': uid, 'status': 'deleted'})
                        else:
                            results.append({'uid': uid, 'status': 'failed', 'error': remove_result})
                except:
                    continue
        
        # Remove expired UIDs
        for uid in uids_to_remove:
            if uid in uid_storage:
                del uid_storage[uid]
        
        return jsonify({
            'success': True,
            'cleaned_up': len(uids_to_remove),
            'results': results
        })
        
    except Exception as e:
        return jsonify({'error': f'Cleanup failed: {str(e)}'}), 500

@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found'}), 404

@app.errorhandler(500)
def internal_error(error):
    return jsonify({'error': 'Internal server error'}), 500

if __name__ == '__main__':
    print("🚀 UID Management Server Starting...")
    print("📡 Ready to accept requests!")
    print("💾 Storage: In-Memory (Vercel Compatible)")
    app.run(host='0.0.0.0', port=5000, debug=True)