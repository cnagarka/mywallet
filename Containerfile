FROM registry.access.redhat.com/ubi9/python-312
WORKDIR /opt/app-root/src
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py importer.py categories.py glyphs.py glyph_shapes.json workbook.py ./
COPY static ./static
# Inside the container it must listen on all interfaces; publish on 127.0.0.1 only.
ENV WALLET_HOST=0.0.0.0 WALLET_DATA=/data
EXPOSE 8765
CMD ["python", "app.py"]
