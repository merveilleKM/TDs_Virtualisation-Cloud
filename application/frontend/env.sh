#!/bin/sh
if [ -n "${API_URL+x}" ]; then
  VALUE="$API_URL"
else
  VALUE="http://localhost:5000"
fi

cat <<EOF > /usr/share/nginx/html/config.js
window.APP_CONFIG = {
  API_URL: "${VALUE}"
};
EOF
