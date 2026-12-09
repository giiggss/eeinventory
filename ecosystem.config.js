module.exports = {
  apps: [
    {
      name: "ee-inventory",
      cwd: __dirname,
      script: "venv/bin/waitress-serve",
      args: "--listen=127.0.0.1:8000 --threads=8 wsgi:application",
      interpreter: "none",
      env: {
        URL_PREFIX: process.env.URL_PREFIX || "/eeinvenotry",
        DATA_DIR: process.env.DATA_DIR || `${__dirname}/data`,
        ACCESS_PASSWORD: process.env.ACCESS_PASSWORD || "change-me",
        APP_SECRET: process.env.APP_SECRET || "change-me-long-random-string",
        TZ_OFFSET: "8",
        TZ: "Asia/Shanghai",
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
