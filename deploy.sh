#!/bin/bash
set -e

echo "🐳 نصب Docker..."
if ! command -v docker &> /dev/null; then
    curl -fsSL https://get.docker.com | sh
    apt-get install -y docker-compose-plugin
fi

echo "📥 دریافت کد از گیت‌هاب..."
mkdir -p /opt
cd /opt
if [ ! -d "parsgoo" ]; then
    git clone https://github.com/kingsadeq8750/parsgoo.git
fi
cd parsgoo
git pull

echo "🚀 شروع سرویس..."
docker compose up -d --build

echo ""
echo "✅ تمام شد!"
echo "آدرس: http://$(hostname -I | awk '{print $1}'):8000"
echo ""
echo "برای دیدن لاگ: docker compose logs -f"
echo "برای توقف: docker compose down"
