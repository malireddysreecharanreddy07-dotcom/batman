# Sport Sphere

**Cloud-Based Sports Event Management and Ticketing Platform**

Sport Sphere is a full-stack Flask web application designed for managing live sports events, ticket tiers, real-time seat inventory, bookings, and instant notifications using AWS (**Amazon DynamoDB**, **Amazon SNS**, **Amazon EC2**, and **AWS IAM Roles / Instance Profiles**).

It supports two modes seamlessly:
- **Local Demo Mode (default when AWS credentials are unavailable):** Persists all events, bookings, and simulated SNS notifications in `instance/demo_data.json`.
- **AWS Mode:** Automatically connects to Amazon DynamoDB and Amazon SNS using Boto3's default credential provider chain (IAM instance profile on EC2).

---

## Key Features

- **Event Discovery (`/` & `/events`):** Browse featured and upcoming sports events across Football, Basketball, Cricket, Tennis, Esports, Athletics, and more with live search, sport, and status filters.
- **Ticket Booking (`/events/<event_id>`):** Inspect venue details, seat availability by tier (`VIP`, `Grandstand`, `General`), calculate totals live, and book 1–10 tickets with instant seat inventory decrement.
- **My Tickets (`/bookings`):** Search bookings by email or booking ID, view a digital event pass modal, and cancel bookings (restoring seat inventory automatically).
- **Organizer Console (`/organizer`):** Full CRUD for sports events (create, edit, delete), live revenue & ticket stats, and an SNS Notification Log showing confirmations, cancellations, and event updates.
- **Amazon SNS Integration:** Publishes real SNS notifications in AWS mode and logs simulated SNS events in local demo mode.

---

## Technology Stack

- **Backend:** Python 3.12, Flask, Boto3, Gunicorn
- **Frontend:** HTML5, CSS3, Vanilla JavaScript
- **Database:** Amazon DynamoDB (AWS Mode) / `instance/demo_data.json` (Local Demo Mode)
- **Notifications:** Amazon SNS
- **Hosting:** Amazon EC2
- **Security:** AWS IAM Roles & Instance Profiles (zero hardcoded credentials)

---

## Project Structure

```text
batman/
├── app.py                     # Single-file Flask backend + DynamoDB/SNS integration
├── requirements.txt           # Python dependencies
├── README.md                  # Documentation & AWS deployment guide
├── .gitignore
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── events.html
│   ├── event_detail.html
│   ├── bookings.html
│   └── organizer.html
├── static/
│   ├── css/
│   │   └── style.css
│   ├── js/
│   │   └── script.js
│   └── images/
└── instance/
    └── demo_data.json         # Persistent local demo storage
```

---

## DynamoDB Table Design

Create three tables in your AWS region (e.g., `us-east-1`):

1. **`SportSphere_Events`**
   - Partition key: `event_id` (String)
2. **`SportSphere_Bookings`**
   - Partition key: `booking_id` (String)
3. **`SportSphere_Notifications`**
   - Partition key: `notification_id` (String)

Example AWS CLI commands:

```bash
aws dynamodb create-table --table-name SportSphere_Events \
  --attribute-definitions AttributeName=event_id,AttributeType=S \
  --key-schema AttributeName=event_id,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST --region us-east-1

aws dynamodb create-table --table-name SportSphere_Bookings \
  --attribute-definitions AttributeName=booking_id,AttributeType=S \
  --key-schema AttributeName=booking_id,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST --region us-east-1

aws dynamodb create-table --table-name SportSphere_Notifications \
  --attribute-definitions AttributeName=notification_id,AttributeType=S \
  --key-schema AttributeName=notification_id,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST --region us-east-1
```

---

## IAM Role & Least-Privilege Policy (EC2 Instance Profile)

Attach an IAM Role (e.g., `SportSphereEC2Role`) to your EC2 instance with the following least-privilege policy (replace `<REGION>` and `<ACCOUNT_ID>`):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "dynamodb:DescribeTable",
        "dynamodb:Scan",
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem",
        "dynamodb:DeleteItem"
      ],
      "Resource": [
        "arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/SportSphere_Events",
        "arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/SportSphere_Bookings",
        "arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/SportSphere_Notifications"
      ]
    },
    {
      "Effect": "Allow",
      "Action": [
        "sns:Publish"
      ],
      "Resource": "arn:aws:sns:<REGION>:<ACCOUNT_ID>:SportSphereNotifications"
    }
  ]
}
```

---

## Amazon SNS Topic Configuration

```bash
aws sns create-topic --name SportSphereNotifications --region us-east-1
aws sns subscribe --topic-arn arn:aws:sns:<REGION>:<ACCOUNT_ID>:SportSphereNotifications \
  --protocol email --notification-endpoint your-email@example.com
```

---

## Environment Variables (Non-Secret)

| Variable | Default | Description |
|---|---|---|
| `AWS_REGION` | `us-east-1` | AWS region for DynamoDB & SNS |
| `DYNAMODB_EVENTS_TABLE` | `SportSphere_Events` | Events table name |
| `DYNAMODB_BOOKINGS_TABLE` | `SportSphere_Bookings` | Bookings table name |
| `DYNAMODB_NOTIFICATIONS_TABLE` | `SportSphere_Notifications` | Notifications table name |
| `SNS_TOPIC_ARN` | *(empty)* | Optional SNS topic ARN for live notifications |
| `SPORT_SPHERE_MODE` | `auto` | `auto`, `aws`, or `demo` |
| `PORT` | `5000` | Server port |

Never store AWS access keys or secret keys in code or frontend files.

---

## Local Installation & Running

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

---

## Amazon EC2 Deployment Steps

1. Launch an Amazon Linux 2023 or Ubuntu 22.04 EC2 instance.
2. Attach the `SportSphereEC2Role` IAM instance profile.
3. Security Group: allow inbound TCP `22` (SSH, restricted to your IP) and `5000` (or `80`/`443` via Nginx).
4. Clone/copy this project onto the instance and run:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export AWS_REGION=us-east-1
export SNS_TOPIC_ARN=arn:aws:sns:us-east-1:<ACCOUNT_ID>:SportSphereNotifications
export SPORT_SPHERE_MODE=aws
gunicorn -w 2 -b 0.0.0.0:5000 app:app
```

---

## Testing

Verify the application endpoints:
- `GET /api/health` — confirms mode (`demo` or `aws`) and configuration.
- `GET /api/stats` — platform statistics.
- `GET /api/events`, `POST /api/events`, `PUT /api/events/<id>`, `DELETE /api/events/<id>`.
- `GET /api/bookings`, `POST /api/bookings`, `POST /api/bookings/<id>/cancel`.
- `GET /api/notifications` — SNS / simulated notification log.
