"""
Railway部署启动文件 - 完整用户管理系统
"""

import os
import sys
from pathlib import Path

# 设置项目路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# Railway环境配置
PORT = int(os.environ.get("PORT", 5000))
DATABASE_URL = os.environ.get("DATABASE_URL")

# 导入完整的web_server应用
from web_server import app

# Railway生产环境配置
if DATABASE_URL:
    # 使用Railway PostgreSQL数据库
    app.config['DATABASE_URL'] = DATABASE_URL
    app.config['DEBUG'] = False
    print(f"✅ Railway环境 - 数据库: PostgreSQL")
else:
    # 开发环境使用SQLite
    print(f"⚠️  开发环境 - 数据库: SQLite")

app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'railway-galaxy-tg-production-key')

if __name__ == '__main__':
    print("🚀 启动银河TG完整用户管理系统")
    print(f"📡 端口: {PORT}")
    print(f"🌍 环境: {'生产' if DATABASE_URL else '开发'}")
    
    app.run(host='0.0.0.0', port=PORT, debug=False)