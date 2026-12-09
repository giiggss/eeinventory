const fs = require("fs");
const path = require("path");

// 只从项目根目录的 .env 读取敏感值；.env 不入库。
function readEnvFile(file) {
  if (!fs.existsSync(file)) return {};
  return fs
    .readFileSync(file, "utf8")
    .split(/\r?\n/)
    .reduce((result, line) => {
      const text = line.trim();
      if (!text || text.startsWith("#")) return result;
      const match = text.match(/^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/);
      if (!match) return result;
      let value = match[2].trim();
      if (
        (value.startsWith('"') && value.endsWith('"')) ||
        (value.startsWith("'") && value.endsWith("'"))
      ) {
        value = value.slice(1, -1);
      }
      result[match[1]] = value;
      return result;
    }, {});
}

const fileEnv = readEnvFile(path.join(__dirname, ".env"));

module.exports = {
  apps: [
    {
      name: "ee-inventory",
      cwd: __dirname,
      script: "venv/bin/waitress-serve",
      args: "--listen=127.0.0.1:8000 --threads=8 wsgi:application",
      interpreter: "none",
      env: {
        // 非敏感配置固定在这里，避免 pm2 resurrect 丢失
        URL_PREFIX: "/eeinvenotry",
        DATA_DIR: path.join(__dirname, "data"),
        TZ_OFFSET: "8",
        TZ: "Asia/Shanghai",
        // 敏感值只从运行时环境或 .env 读取，不写死在仓库
        ACCESS_PASSWORD: process.env.ACCESS_PASSWORD || fileEnv.ACCESS_PASSWORD || "",
        APP_SECRET: process.env.APP_SECRET || fileEnv.APP_SECRET || "",
      },
      autorestart: true,
      max_restarts: 10,
      restart_delay: 3000,
      max_memory_restart: "300M",
      merge_logs: true,
      time: true,
    },
  ],
};
