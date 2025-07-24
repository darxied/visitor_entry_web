
from flask import Flask, request, jsonify, render_template
import csv
from datetime import datetime

app = Flask(__name__)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/submit', methods=['POST'])
def submit():
    data = request.json
    name = data.get('name')
    contact = data.get('contact')
    purpose = data.get('purpose')
    time_in = data.get('timeIn')
    time_out = data.get('timeOut')

    with open('visitor_data.csv', 'a', newline='') as file:
        writer = csv.writer(file)
        if file.tell() == 0:
            writer.writerow(['Name', 'Contact', 'Purpose', 'Time In', 'Time Out', 'Date'])
        writer.writerow([name, contact, purpose, time_in, time_out, datetime.now().strftime('%Y-%m-%d')])

    return jsonify({'status': 'success', 'message': 'Visitor added successfully'})

if __name__ == '__main__':
    app.run(debug=True)
