QUEUEFLOW / DIGITAL QUEUE PREDICTOR - UPDATED BUILD
==================================================

WINDOWS SETUP
1. ZIP extract karke QueueFlow folder open karein.
2. Internet on rakhein (pehli baar Python packages install honge).
3. run.bat par double-click karein, ya VS Code terminal mein:
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   python app.py
4. PC par browser: http://127.0.0.1:5000
5. Same Wi-Fi par phone se: http://YOUR-PC-IP:5000
   PC IP dekhne ke liye CMD mein ipconfig chalayein aur IPv4 Address use karein.
   Windows Firewall prompt aaye to Private Network access allow karein.

DEMO ADMIN LOGIN (fresh database only)
Username: admin
Password: admin123

DEMO STAFF LOGIN (fresh database only)
Username: staff
Password: staff123

FEATURES
- Login/logout and admin-only queue controls
- Customer registration and unique queue token
- Live dashboard, queue list, service counts and analytics
- Admin can call next token and complete tokens
- Appointments, notifications, feedback and profile/password settings
- Optional local webcam face count; detected face regions are pixelated
- Shared camera worker avoids reopening webcam on browser refresh
- Responsive layout for desktop and mobile

IMPORTANT
- Existing queue.db ko delete na karein; uska backup rakhein.
- Demo passwords ko real deployment se pehle change karein.
- Camera feature PC ke local webcam ko use karta hai, phone ke browser camera ko nahi.
- Face detection sirf estimate hai; lighting, angle aur camera quality se count badal sakta hai.
- Camera unavailable ho to baaki website features phir bhi kaam karte hain.
- Ye development server hai; public internet par deploy karne se pehle production server, HTTPS, CSRF protection aur stronger admin credentials configure karein.
