# Use an official Node runtime as a parent image
FROM node:20-slim

# Set the working directory in the container
WORKDIR /app

# Copy package.json and package-lock.json (or yarn.lock) first
# This leverages Docker cache: dependencies are only re-installed if these files change
COPY package*.json ./

# Install project dependencies
RUN npm install

# Copy the rest of the frontend application code into the container at /app
COPY . .

# Make port 5173 available to the world outside this container (Vite default)
EXPOSE 5173

# Run the Vite development server when the container launches
# Use --host to ensure the server is accessible from outside the container
CMD ["npm", "run", "dev", "--", "--host"] 