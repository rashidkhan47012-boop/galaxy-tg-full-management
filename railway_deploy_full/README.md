# 🚀 银河TG完整用户管理系统 - Railway部署

## 📋 包含功能

✅ **完整Web管理界面**
✅ **用户创建/编辑/删除**
✅ **许可证时间管理**
✅ **硬件绑定管理**
✅ **用户统计报表**
✅ **权限角色管理**
✅ **在线许可证验证API**

## 🚀 部署步骤

1. **上传到GitHub**
   - 仓库名：`galaxy-tg-full-management`
   - 上传此文件夹中的所有文件

2. **Railway部署**
   - 访问 https://railway.app
   - 连接GitHub仓库
   - 添加PostgreSQL数据库服务
   - 自动部署完成

3. **环境变量**
   ```
   SECRET_KEY=your-production-secret-key
   FLASK_ENV=production
   ```

## 🌐 访问信息

- **管理员账号**: admin_user / peng65163
- **管理界面**: https://your-app.railway.app
- **API接口**: https://your-app.railway.app/api

## 📁 文件结构

```
📁 railway_deploy_full/
├── 🌐 web_server.py          (完整Flask管理后台)
├── 🚀 railway_start.py       (Railway启动文件)
├── ⚙️ railway.toml           (Railway配置)
├── 📦 requirements.txt       (依赖包)
├── 🗄️ tg_monitor.db          (用户数据库)
├── 📁 templates/             (完整HTML模板)
└── 📁 app/                   (完整后端服务)
    ├── 🔐 auth/              (认证模块)
    ├── 🗄️ data/              (数据模块)
    ├── 🔧 services/          (服务模块)
    ├── ⚙️ core/              (核心配置)
    └── 🛠️ utils/             (工具模块)
```

## 🎯 部署后配置

更新主应用中的许可证验证服务器地址：
```python
# app/services/online_license_validator.py
self.server_urls = [
    "https://your-app.railway.app/api",
    # 其他备用服务器...
]
```