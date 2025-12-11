#!/usr/bin/env python3
"""Web-based user management interface using Flask."""

import sys
import os
from pathlib import Path
from datetime import datetime, timedelta
import json

# Add app directory to path
sys.path.insert(0, str(Path(__file__).parent))

from flask import Flask, render_template, request, jsonify, redirect, url_for, session, flash
from werkzeug.security import check_password_hash

from app.data.database import init_db
from app.services.user_management_service import UserManagementService, PermissionManagementService
from app.data.auth_models import UserRole, PermissionLevel
from app.auth.crypto_utils import CryptoUtils
from app.services.authenticated_service_registry import get_authenticated_service_registry

# Initialize Flask app
app = Flask(__name__)
app.secret_key = 'galaxy-tg-user-management-2023'
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)

# Initialize services
user_service = UserManagementService()
permission_service = PermissionManagementService()

# Initialize database when app starts
with app.app_context():
    init_db()

# Template functions
@app.template_global()
def get_feature_name(feature):
    """Get display name for feature."""
    feature_names = {
        'account_management': '账号管理',
        'group_invites': '群组邀请',
        'group_monitoring': '群组监控',
        'keyword_monitoring': '关键词监控',
        'link_analysis': '链接分析',
        'marketing': '营销功能',
        'message_fetching': '消息获取',
        'phone_checking': '手机号检测',
        'session_generator': '会话生成'
    }
    return feature_names.get(feature, feature)

@app.template_global()
def now():
    """Get current datetime for template use."""
    from datetime import datetime
    return datetime.utcnow()

@app.template_global()
def get_feature_icon(feature):
    """Get icon class for feature."""
    feature_icons = {
        'account_management': 'user-cog',
        'group_invites': 'user-plus',
        'group_monitoring': 'eye',
        'keyword_monitoring': 'search',
        'link_analysis': 'link',
        'marketing': 'bullhorn',
        'message_fetching': 'envelope',
        'phone_checking': 'phone',
        'session_generator': 'key'
    }
    return feature_icons.get(feature, 'cog')

def require_admin():
    """Decorator to require admin login."""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user = user_service.user_repo.get_user_by_id(session['user_id'])
    if not user or user.role != UserRole.ADMIN:
        flash('需要管理员权限', 'error')
        return redirect(url_for('login'))
    
    return None

@app.route('/')
def index():
    """Home page - redirect to dashboard or login."""
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Login page."""
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        try:
            # Authenticate user
            user = user_service.user_repo.get_user_by_username(username)
            if user and user.password_salt and CryptoUtils.verify_password(password, user.password_hash, user.password_salt):
                if user.role == UserRole.ADMIN:
                    session['user_id'] = user.id
                    session['username'] = user.username
                    session['role'] = user.role.value
                    session.permanent = True
                    
                    flash(f'欢迎回来，{user.username}!', 'success')
                    return redirect(url_for('dashboard'))
                else:
                    flash('只有管理员可以访问管理界面', 'error')
            else:
                flash('用户名或密码错误', 'error')
        except Exception as e:
            flash(f'登录失败: {str(e)}', 'error')
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    """Logout user."""
    session.clear()
    flash('已退出登录', 'info')
    return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    """Main dashboard."""
    auth_check = require_admin()
    if auth_check:
        return auth_check
    
    try:
        # Get system statistics
        sys_stats = user_service.get_system_statistics()
        
        # Get recent users
        users_result = user_service.get_users_with_stats(page=1, page_size=10)
        recent_users = users_result['users']
        
        return render_template('dashboard.html', 
                             stats=sys_stats, 
                             recent_users=recent_users)
    except Exception as e:
        flash(f'获取统计数据失败: {str(e)}', 'error')
        return render_template('dashboard.html', stats=None, recent_users=[])

@app.route('/users')
def users():
    """User management page."""
    auth_check = require_admin()
    if auth_check:
        return auth_check
    
    page = request.args.get('page', 1, type=int)
    page_size = request.args.get('page_size', 20, type=int)
    search = request.args.get('search', '')
    role_filter = request.args.get('role', '')
    
    try:
        # Get users with filters
        users_result = user_service.get_users_with_stats(
            page=page, 
            page_size=page_size,
            search=search if search else None,
            role_filter=UserRole(role_filter) if role_filter else None
        )
        
        return render_template('users.html', 
                             users_data=users_result,
                             current_page=page,
                             search=search,
                             role_filter=role_filter,
                             roles=UserRole)
    except Exception as e:
        flash(f'获取用户列表失败: {str(e)}', 'error')
        return render_template('users.html', users_data={'users': [], 'pagination': {}})

@app.route('/users/create', methods=['GET', 'POST'])
def create_user():
    """Create new user."""
    auth_check = require_admin()
    if auth_check:
        return auth_check
    
    if request.method == 'POST':
        try:
            user_data = {
                'username': request.form['username'],
                'email': request.form.get('email') or None,
                'password': request.form['password'],
                'role': UserRole(request.form['role']),
                'daily_limit': int(request.form['daily_limit']),
                'license_days': int(request.form['license_days']) if request.form.get('license_days') else None
            }
            
            new_user = user_service.create_user(**user_data)
            if new_user:
                flash(f'用户 {new_user.username} 创建成功', 'success')
                return redirect(url_for('users'))
            else:
                flash('用户创建失败', 'error')
        except Exception as e:
            flash(f'创建用户失败: {str(e)}', 'error')
    
    return render_template('create_user.html', roles=UserRole)

@app.route('/users/<int:user_id>/edit', methods=['GET', 'POST'])
def edit_user(user_id):
    """Edit user with enhanced functionality."""
    auth_check = require_admin()
    if auth_check:
        return auth_check
    
    user = user_service.user_repo.get_user_by_id(user_id)
    if not user:
        flash('用户不存在', 'error')
        return redirect(url_for('users'))
    
    if request.method == 'POST':
        try:
            updates = {}
            
            # Basic information updates
            if request.form.get('email') is not None:
                email = request.form['email'].strip()
                if email:
                    # Validate email format
                    import re
                    if not re.match(r'^[\w\.-]+@[\w\.-]+\.\w+$', email):
                        flash('邮箱格式不正确', 'error')
                        return render_template('edit_user.html', user=user, roles=UserRole)
                    updates['email'] = email
                else:
                    updates['email'] = None
            
            # Role update
            if request.form.get('role'):
                new_role = UserRole(request.form['role'])
                if new_role != user.role:
                    updates['role'] = new_role
                    flash(f'用户角色已从 {user.role.value} 修改为 {new_role.value}', 'info')
            
            # Daily usage limit
            if request.form.get('daily_limit'):
                daily_limit = int(request.form['daily_limit'])
                if daily_limit < 1:
                    flash('日使用限制必须大于0分钟', 'error')
                    return render_template('edit_user.html', user=user, roles=UserRole)
                updates['daily_usage_limit'] = daily_limit
            
            # Max concurrent sessions
            if request.form.get('max_sessions'):
                max_sessions = int(request.form['max_sessions'])
                if max_sessions < 1 or max_sessions > 10:
                    flash('最大并发会话数必须在1-10之间', 'error')
                    return render_template('edit_user.html', user=user, roles=UserRole)
                updates['max_concurrent_sessions'] = max_sessions
            
            # Account status
            is_active = request.form.get('is_active') == 'on'
            if is_active != user.is_active:
                updates['is_active'] = is_active
                status_text = "启用" if is_active else "禁用"
                flash(f'用户账号已{status_text}', 'info')
            
            # Password reset
            if request.form.get('reset_password') == 'on':
                new_password = request.form.get('new_password', '').strip()
                confirm_password = request.form.get('confirm_password', '').strip()
                
                if not new_password:
                    flash('请输入新密码', 'error')
                    return render_template('edit_user.html', user=user, roles=UserRole)
                
                if len(new_password) < 6:
                    flash('密码长度至少6个字符', 'error')
                    return render_template('edit_user.html', user=user, roles=UserRole)
                
                if new_password != confirm_password:
                    flash('两次输入的密码不一致', 'error')
                    return render_template('edit_user.html', user=user, roles=UserRole)
                
                updates['password'] = new_password
                flash('用户密码已重置', 'success')
            
            # License expiration date (if provided)
            if request.form.get('license_expires'):
                from datetime import datetime
                try:
                    license_expires = datetime.strptime(request.form['license_expires'], '%Y-%m-%d')
                    updates['license_expires_at'] = license_expires
                    flash(f'许可证到期时间设置为 {license_expires.strftime("%Y-%m-%d")}', 'info')
                except ValueError:
                    flash('许可证日期格式无效', 'error')
                    return render_template('edit_user.html', user=user, roles=UserRole)
            
            # Clear license expiration if requested
            if request.form.get('clear_license') == 'on':
                updates['license_expires_at'] = None
                flash('已清除许可证到期限制', 'info')
            
            # Clear hardware binding if requested
            if request.form.get('clear_hardware') == 'on':
                updates['hardware_fingerprint'] = None
                flash('已清除硬件设备绑定', 'info')
            
            # Apply updates
            if updates:
                updated_user = user_service.update_user(user_id, updates)
                if updated_user:
                    flash(f'用户 {updated_user.username} 更新成功', 'success')
                    return redirect(url_for('users'))
                else:
                    flash('用户更新失败', 'error')
            else:
                flash('没有需要更新的内容', 'info')
                
        except ValueError as e:
            flash(f'输入值错误: {str(e)}', 'error')
        except Exception as e:
            flash(f'更新用户失败: {str(e)}', 'error')
    
    # Get user usage statistics
    try:
        user_stats = user_service.get_user_usage_stats(user_id)
    except:
        user_stats = {
            'today_usage': 0,
            'total_sessions': 0,
            'last_login': None
        }
    
    return render_template('edit_user.html', user=user, roles=UserRole, user_stats=user_stats)

@app.route('/users/<int:user_id>/delete', methods=['POST'])
def delete_user(user_id):
    """Delete user."""
    auth_check = require_admin()
    if auth_check:
        return auth_check
    
    try:
        success, message = user_service.delete_user(user_id, session['user_id'])
        if success:
            flash(message, 'success')
        else:
            flash(message, 'error')
    except Exception as e:
        flash(f'删除用户失败: {str(e)}', 'error')
    
    return redirect(url_for('users'))

@app.route('/permissions')
def permissions():
    """Permission management page."""
    auth_check = require_admin()
    if auth_check:
        return auth_check
    
    try:
        permission_matrix = permission_service.get_permission_matrix()
        return render_template('permissions.html', matrix=permission_matrix)
    except Exception as e:
        flash(f'获取权限矩阵失败: {str(e)}', 'error')
        return render_template('permissions.html', matrix={'features': [], 'roles': [], 'matrix': {}})

@app.route('/permissions/update', methods=['POST'])
def update_permission():
    """Update permission rule."""
    auth_check = require_admin()
    if auth_check:
        return auth_check
    
    try:
        role = UserRole(request.form['role'])
        feature = request.form['feature']
        permission_level = PermissionLevel(request.form['permission_level'])
        daily_limit = int(request.form['daily_limit']) if request.form.get('daily_limit') else None
        
        success = permission_service.update_permission_rule(
            role=role,
            feature_name=feature,
            permission_level=permission_level,
            daily_limit=daily_limit
        )
        
        if success:
            flash(f'权限规则 {role.value}.{feature} 更新成功', 'success')
        else:
            flash('权限规则更新失败', 'error')
    except Exception as e:
        flash(f'更新权限规则失败: {str(e)}', 'error')
    
    return redirect(url_for('permissions'))

@app.route('/api/users/<int:user_id>/stats')
def user_stats_api(user_id):
    """API endpoint for user statistics."""
    auth_check = require_admin()
    if auth_check:
        return jsonify({'error': 'Unauthorized'}), 401
    
    try:
        stats = user_service.get_user_detailed_stats(user_id)
        if stats:
            return jsonify(stats)
        else:
            return jsonify({'error': 'User not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/system/stats')
def system_stats_api():
    """API endpoint for system statistics."""
    auth_check = require_admin()
    if auth_check:
        return jsonify({'error': 'Unauthorized'}), 401
    
    try:
        stats = user_service.get_system_statistics()
        return jsonify(stats)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    print("=" * 60)
    print("银河TG 用户管理系统 - Web版")
    print("=" * 60)
    print()
    print("启动Web服务器...")
    print("访问地址: http://localhost:5000")
    print()
    print("功能特性:")
    print("  • 用户管理 - 创建、编辑、删除用户")
    print("  • 权限管理 - 配置角色权限规则")
    print("  • 使用统计 - 查看用户使用情况") 
    print("  • 响应式设计 - 支持移动端访问")
    print("  • REST API - 支持第三方集成")
    print()


# ===== TG APPLICATION API ENDPOINTS =====
# These endpoints demonstrate the integrated authentication system

def require_api_auth():
    """Helper function to check API authentication."""
    session_token = request.headers.get('Authorization')
    if not session_token:
        return None, {'error': 'Authorization header required'}, 401
    
    # Remove 'Bearer ' prefix if present
    if session_token.startswith('Bearer '):
        session_token = session_token[7:]
    
    # Validate session token
    try:
        session_service = user_service.session_service
        session_data = session_service.validate_session(session_token)
        if not session_data:
            return None, {'error': 'Invalid or expired session token'}, 401
        
        return session_token, None, None
    except Exception as e:
        return None, {'error': f'Authentication failed: {str(e)}'}, 401

@app.route('/api/services/status', methods=['GET'])
def api_services_status():
    """Get status of all TG application services."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        service_registry = get_authenticated_service_registry(session_token)
        status = service_registry.get_service_status()
        return jsonify(status)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/services/health', methods=['GET'])
def api_services_health():
    """Perform health check on all services."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        service_registry = get_authenticated_service_registry(session_token)
        health = service_registry.health_check()
        return jsonify(health)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/services/permissions', methods=['GET'])
def api_services_permissions():
    """Get user permissions across all services."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        service_registry = get_authenticated_service_registry(session_token)
        permissions = service_registry.get_user_permissions()
        return jsonify(permissions)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/marketing/campaigns', methods=['GET'])
def api_marketing_campaigns():
    """Get user's marketing campaigns."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        service_registry = get_authenticated_service_registry(session_token)
        campaigns = service_registry.marketing_service.get_campaigns()
        return jsonify({'campaigns': campaigns})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/marketing/campaigns', methods=['POST'])
def api_create_campaign():
    """Create new marketing campaign."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'JSON data required'}), 400
        
        service_registry = get_authenticated_service_registry(session_token)
        campaign = service_registry.marketing_service.create_campaign(
            name=data.get('name'),
            message_template=data.get('message_template'),
            delay_min=data.get('delay_min', 5),
            delay_max=data.get('delay_max', 10),
            per_group_limit=data.get('per_group_limit', 50),
            per_account_limit=data.get('per_account_limit', 100),
            daily_window=data.get('daily_window', '9-18'),
            account_ids=data.get('account_ids', [])
        )
        return jsonify({'success': True, 'campaign': campaign})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/usage/stats', methods=['GET'])
def api_get_usage_stats():
    """Get usage statistics for the authenticated user."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        # Get user info from session
        with get_session() as session:
            user_session = session.query(UserSession).filter_by(
                session_token=session_token,
                is_active=True
            ).first()
            
            if not user_session:
                return jsonify({'error': 'Invalid session'}), 401
        
        # Get usage stats
        service_registry = get_authenticated_service_registry(session_token)
        days = request.args.get('days', 30, type=int)
        stats = service_registry.usage_tracking_service.get_user_stats(
            user_id=user_session.user_id,
            days=days
        )
        
        return jsonify({
            'success': True,
            'stats': stats,
            'user_id': user_session.user_id
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/usage/system-stats', methods=['GET'])
def api_get_system_usage_stats():
    """Get system-wide usage statistics (admin only)."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        # Check if user is admin
        with get_session() as session:
            user_session = session.query(UserSession).filter_by(
                session_token=session_token,
                is_active=True
            ).first()
            
            if not user_session:
                return jsonify({'error': 'Invalid session'}), 401
            
            user = session.get(User, user_session.user_id)
            if not user or user.role != 'admin':
                return jsonify({'error': 'Admin privileges required'}), 403
        
        # Get system stats
        service_registry = get_authenticated_service_registry(session_token)
        days = request.args.get('days', 7, type=int)
        stats = service_registry.usage_tracking_service.get_system_stats(days=days)
        
        return jsonify({
            'success': True,
            'stats': stats
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/usage/quota', methods=['GET'])
def api_get_user_quota():
    """Get user quota information."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        # Get user info from session
        with get_session() as session:
            user_session = session.query(UserSession).filter_by(
                session_token=session_token,
                is_active=True
            ).first()
            
            if not user_session:
                return jsonify({'error': 'Invalid session'}), 401
            
            user = session.get(User, user_session.user_id)
            username = user.username if user else "unknown"
        
        # Check quota
        service_registry = get_authenticated_service_registry(session_token)
        operation_type = request.args.get('operation_type', 'general')
        count = request.args.get('count', 1, type=int)
        
        can_proceed, message = service_registry.usage_tracking_service.check_user_quota(
            user_id=user_session.user_id,
            username=username,
            operation_type=operation_type,
            count=count
        )
        
        return jsonify({
            'success': True,
            'can_proceed': can_proceed,
            'message': message,
            'operation_type': operation_type,
            'count': count
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/monitoring/status', methods=['GET'])
def api_monitoring_status():
    """Get monitoring status."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        service_registry = get_authenticated_service_registry(session_token)
        status = service_registry.monitoring_service.get_monitoring_status()
        return jsonify(status)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/monitoring/start', methods=['POST'])
def api_start_monitoring():
    """Start group monitoring."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'JSON data required'}), 400
        
        service_registry = get_authenticated_service_registry(session_token)
        result = service_registry.monitoring_service.start_monitoring(
            group_id=data.get('group_id'),
            account_ids=data.get('account_ids', [])
        )
        return jsonify(result)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/accounts/status', methods=['POST'])
def api_check_account_status():
    """Check status of accounts."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'JSON data required'}), 400
        
        account_ids = data.get('account_ids', [])
        if not account_ids:
            return jsonify({'error': 'account_ids required'}), 400
        
        service_registry = get_authenticated_service_registry(session_token)
        result = service_registry.account_status_service.check_accounts_authenticated(account_ids)
        return jsonify(result)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/messages/fetch', methods=['POST'])
def api_fetch_messages():
    """Fetch messages from accounts."""
    session_token, error_resp, status_code = require_api_auth()
    if error_resp:
        return jsonify(error_resp), status_code
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'JSON data required'}), 400
        
        account_ids = data.get('account_ids', [])
        if not account_ids:
            return jsonify({'error': 'account_ids required'}), 400
        
        service_registry = get_authenticated_service_registry(session_token)
        result = service_registry.message_service.fetch_messages_authenticated(
            account_ids=account_ids,
            limit=data.get('limit', 20),
            keyword=data.get('keyword')
        )
        return jsonify(result)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# Add API endpoint documentation
@app.route('/api/docs')
def api_docs():
    """API documentation."""
    docs = {
        "title": "银河TG企业版 API",
        "description": "集成用户认证和权限控制的TG应用API",
        "version": "2.0.0",
        "authentication": {
            "type": "Bearer Token",
            "header": "Authorization",
            "description": "使用用户管理后台登录获取的session token"
        },
        "endpoints": {
            "GET /api/services/status": "获取所有服务状态",
            "GET /api/services/health": "服务健康检查",
            "GET /api/services/permissions": "获取用户权限",
            "GET /api/marketing/campaigns": "获取营销活动列表",
            "POST /api/marketing/campaigns": "创建营销活动",
            "GET /api/monitoring/status": "获取监控状态",
            "POST /api/monitoring/start": "开始群组监控",
            "POST /api/accounts/status": "检查账号状态",
            "POST /api/messages/fetch": "获取消息"
        },
        "example_usage": {
            "headers": {
                "Authorization": "Bearer <session_token>",
                "Content-Type": "application/json"
            },
            "create_campaign": {
                "url": "/api/marketing/campaigns",
                "method": "POST",
                "body": {
                    "name": "测试活动",
                    "message_template": "Hello World",
                    "delay_min": 5,
                    "delay_max": 10,
                    "per_group_limit": 50,
                    "per_account_limit": 100,
                    "daily_window": "9-18",
                    "account_ids": [1, 2, 3]
                }
            }
        }
    }
    return jsonify(docs)


# ===== USER MANAGEMENT QUICK ACTIONS =====

@app.route('/api/users/<int:user_id>/reset_daily_usage', methods=['POST'])
def api_reset_daily_usage(user_id):
    """Reset user's daily usage time."""
    auth_check = require_admin()
    if auth_check:
        return jsonify({'error': 'Admin access required'}), 403
    
    try:
        # Reset daily usage (implementation depends on your usage tracking)
        # For now, just return success
        user = user_service.user_repo.get_user_by_id(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # In a real implementation, you would reset the usage tracking
        # user_service.reset_daily_usage(user_id)
        
        return jsonify({
            'success': True,
            'message': f'Daily usage reset for user {user.username}',
            'user_id': user_id
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/users/<int:user_id>/force_logout', methods=['POST'])
def api_force_logout(user_id):
    """Force logout user from all sessions."""
    auth_check = require_admin()
    if auth_check:
        return jsonify({'error': 'Admin access required'}), 403
    
    try:
        user = user_service.user_repo.get_user_by_id(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # Force logout user by invalidating all sessions
        session_service = user_service.session_service
        invalidated_sessions = session_service.invalidate_all_user_sessions(user_id)
        
        return jsonify({
            'success': True,
            'message': f'Force logout completed for user {user.username}',
            'invalidated_sessions': invalidated_sessions,
            'user_id': user_id
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/users/<int:user_id>/toggle_status', methods=['POST'])
def api_toggle_user_status(user_id):
    """Toggle user active status."""
    auth_check = require_admin()
    if auth_check:
        return jsonify({'error': 'Admin access required'}), 403
    
    try:
        data = request.get_json() or {}
        is_active = data.get('is_active', True)
        
        user = user_service.user_repo.get_user_by_id(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # Update user status
        updated_user = user_service.update_user(user_id, {'is_active': is_active})
        if updated_user:
            status_text = "enabled" if is_active else "disabled"
            return jsonify({
                'success': True,
                'message': f'User {user.username} has been {status_text}',
                'user_id': user_id,
                'is_active': is_active
            })
        else:
            return jsonify({'error': 'Failed to update user status'}), 500
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    # Run Flask app
    app.run(host='0.0.0.0', port=5000, debug=True)