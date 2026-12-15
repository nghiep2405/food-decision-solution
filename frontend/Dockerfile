FROM node:22-alpine

WORKDIR /app

# Copy dependency manifests first so Docker can reuse the npm cache layer.
COPY package.json package-lock.json ./
RUN npm ci

# Copy the application only after dependencies have been installed.
COPY . .

EXPOSE 5173

# Vite must listen on all container interfaces, not only 127.0.0.1.
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
