# Use an official Python runtime as a parent image
FROM python:3.11-slim

# Set the working directory in the container
WORKDIR /app

# Copy the requirements file into the container at /app
COPY requirements.txt .

# Install any needed packages specified in requirements.txt
# --no-cache-dir: Disables the cache, which reduces the image size
# --trusted-host pypi.python.org: Can help in some network environments
RUN pip install --no-cache-dir --trusted-host pypi.python.org -r requirements.txt

# Copy the entire service_registry package into the container at /app/service_registry
COPY service_registry ./service_registry

# Expose port 8000 to the outside world
EXPOSE 8000

# Command to run the application
# Use --host 0.0.0.0 to make the app accessible from outside the container
CMD ["uvicorn", "service_registry.main:app", "--host", "0.0.0.0", "--port", "8000"]
