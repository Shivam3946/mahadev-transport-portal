import csv
import io
import json
import os
import re
from datetime import date, datetime

from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func, inspect, text
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "mahadev-transport-secure-key-2026")

# Normalize PostgreSQL URL so SQLAlchemy uses psycopg2-binary cleanly
raw_db_url = os.environ.get("DATABASE_URL", "").strip()
if raw_db_url.startswith("postgres://"):
    raw_db_url = raw_db_url.replace("postgres://", "postgresql+psycopg2://", 1)
elif raw_db_url.startswith("postgresql://") and not raw_db_url.startswith("postgresql+psycopg2://"):
    raw_db_url = raw_db_url.replace("postgresql://", "postgresql+psycopg2://", 1)

if not raw_db_url:
    os.makedirs(app.instance_path, exist_ok=True)
    raw_db_url = "sqlite:///" + os.path.join(app.instance_path, "mahadev_local.db")

app.config["SQLALCHEMY_DATABASE_URI"] = raw_db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 280,
}

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "कृपया आगे बढ़ने के लिए लॉगिन करें / Please log in to continue."


def fmt_date_dmy(val):
    if not val:
        return "-"
    if isinstance(val, (datetime, date)):
        return val.strftime("%d-%m-%Y")
    s = str(val).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(3)}-{m[2]}-{m[1]}"
    return s


app.jinja_env.filters["dmy"] = fmt_date_dmy


# -------------------- DATABASE MODELS --------------------

class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    full_name = db.Column(db.String(120), nullable=False, default="Prakash Rai")
    role = db.Column(db.String(40), nullable=False, default="Director")
    password_hash = db.Column(db.String(255), nullable=False)
    recovery_hint = db.Column(db.String(200), default="Director Recovery Key")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, raw_password: str):
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)


class DispatchEntry(db.Model):
    __tablename__ = "dispatch_entries"
    id = db.Column(db.Integer, primary_key=True)
    sr_no = db.Column(db.Integer, nullable=False, index=True)
    challan_no = db.Column(db.String(60), default="", index=True)
    dispatch_date = db.Column(db.String(20), default="", index=True)
    vehicle_no = db.Column(db.String(60), default="", index=True)
    driver_name = db.Column(db.String(120), default="")
    driver_mobile = db.Column(db.String(40), default="")
    owner_mobile = db.Column(db.String(40), default="")
    party_name = db.Column(db.String(160), default="")
    from_location = db.Column(db.String(160), default="")
    to_location = db.Column(db.String(160), default="")
    material = db.Column(db.String(160), default="")
    qty = db.Column(db.Float, default=0.0)
    receive_weight = db.Column(db.String(60), default="")
    rate = db.Column(db.Float, default=0.0)
    freight_amount = db.Column(db.Float, default=0.0)
    driver_advance = db.Column(db.Float, default=0.0)
    diesel = db.Column(db.Float, default=0.0)
    party_advance = db.Column(db.Float, default=0.0)
    bilty_charge = db.Column(db.Float, default=0.0)
    ac_transfer = db.Column(db.Float, default=0.0)
    tarpaulin_advance = db.Column(db.Float, default=0.0)
    total_deduction = db.Column(db.Float, default=0.0)
    balance = db.Column(db.Float, default=0.0)
    received_amount = db.Column(db.Float, default=0.0)
    payment_status = db.Column(db.String(30), default="Pending")
    gps = db.Column(db.String(120), default="")
    remarks = db.Column(db.String(255), default="")
    is_archived = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @staticmethod
    def _parse_gps_amount(gps_val):
        if gps_val is None:
            return 0.0
        s = str(gps_val).strip()
        if not s:
            return 0.0
        m = re.search(r"[+-]?\d+(?:,\d{2,3})*(?:\.\d+)?|[+-]?\.\d+", s)
        if not m:
            return 0.0
        cleaned = m.group(0).replace(",", "")
        try:
            return float(cleaned)
        except ValueError:
            return 0.0

    def recalculate(self):
        self.qty = float(self.qty or 0.0)
        self.rate = float(self.rate or 0.0)
        self.driver_advance = float(self.driver_advance or 0.0)
        self.diesel = float(self.diesel or 0.0)
        self.party_advance = float(self.party_advance or 0.0)
        self.bilty_charge = float(self.bilty_charge or 0.0)
        self.ac_transfer = float(self.ac_transfer or 0.0)
        self.tarpaulin_advance = float(self.tarpaulin_advance or 0.0)
        self.received_amount = float(self.received_amount or 0.0)
        gps_amt = self._parse_gps_amount(self.gps)

        self.freight_amount = round(self.qty * self.rate, 2)
        self.total_deduction = round(
            self.driver_advance
            + self.diesel
            + self.party_advance
            + self.bilty_charge
            + self.ac_transfer
            + self.tarpaulin_advance
            + gps_amt,
            2,
        )
        self.balance = round(self.freight_amount - self.total_deduction, 2)

        if self.payment_status not in {"Pending", "Partial", "Settled"}:
            if self.received_amount <= 0:
                self.payment_status = "Pending"
            elif self.balance > 0 and self.received_amount < self.balance:
                self.payment_status = "Partial"
            elif self.balance > 0 and self.received_amount >= self.balance:
                self.payment_status = "Settled"
            else:
                self.payment_status = "Pending"

    def to_dict(self):
        return {
            "id": self.id,
            "sr_no": self.sr_no,
            "challan_no": self.challan_no,
            "dispatch_date": self.dispatch_date,
            "vehicle_no": self.vehicle_no,
            "driver_name": self.driver_name,
            "driver_mobile": self.driver_mobile,
            "owner_mobile": self.owner_mobile,
            "party_name": self.party_name,
            "from_location": self.from_location,
            "to_location": self.to_location,
            "material": self.material,
            "qty": self.qty,
            "receive_weight": self.receive_weight,
            "rate": self.rate,
            "freight_amount": self.freight_amount,
            "driver_advance": self.driver_advance,
            "diesel": self.diesel,
            "party_advance": self.party_advance,
            "bilty_charge": self.bilty_charge,
            "ac_transfer": self.ac_transfer,
            "tarpaulin_advance": self.tarpaulin_advance,
            "total_deduction": self.total_deduction,
            "balance": self.balance,
            "received_amount": self.received_amount,
            "payment_status": self.payment_status,
            "gps": self.gps,
            "remarks": self.remarks,
        }


class CustomColumn(db.Model):
    __tablename__ = "custom_columns"
    id = db.Column(db.Integer, primary_key=True)
    name_en = db.Column(db.String(100), nullable=False)
    name_hi = db.Column(db.String(100), default="")
    col_type = db.Column(db.String(30), default="text")
    sort_order = db.Column(db.Integer, default=0)


class CustomRow(db.Model):
    __tablename__ = "custom_rows"
    id = db.Column(db.Integer, primary_key=True)
    row_date = db.Column(db.String(20), nullable=False)
    data_json = db.Column(db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def get_data(self):
        try:
            return json.loads(self.data_json or "{}")
        except Exception:
            return {}


class PaymentVoucher(db.Model):
    __tablename__ = "payment_vouchers"
    id = db.Column(db.Integer, primary_key=True)
    voucher_no = db.Column(db.String(80), default="")
    voucher_date = db.Column(db.String(20), default="")
    debited_to = db.Column(db.String(160), default="MAHADEV TRANSPORT")
    pan_no = db.Column(db.String(40), default="")
    top_bank = db.Column(db.String(120), default="")
    top_ac = db.Column(db.String(80), default="")
    ifsc_code = db.Column(db.String(40), default="")
    rupees_words = db.Column(db.String(300), default="")
    bot_bank = db.Column(db.String(120), default="")
    bot_ac = db.Column(db.String(80), default="")
    cheque_no = db.Column(db.String(80), default="")
    cheque_date = db.Column(db.String(20), default="")
    total_deduct = db.Column(db.Float, default=0.0)
    net_payable = db.Column(db.Float, default=0.0)
    routes_summary = db.Column(db.Text, default="")
    vehicles_summary = db.Column(db.Text, default="")
    payload_json = db.Column(db.Text, nullable=False)
    is_archived = db.Column(db.Boolean, default=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class PartyDetail(db.Model):
    __tablename__ = "party_details"
    id = db.Column(db.Integer, primary_key=True)
    party_name = db.Column(db.String(200), default="")
    party_address = db.Column(db.String(255), default="")
    mobile_numbers_text = db.Column(db.String(255), default="")
    entry_date = db.Column(db.String(20), default="")
    total_freight = db.Column(db.Float, default=0.0)
    total_deduct = db.Column(db.Float, default=0.0)
    total_balance = db.Column(db.Float, default=0.0)
    vehicles_summary = db.Column(db.Text, default="")
    payload_json = db.Column(db.Text, nullable=False)
    is_archived = db.Column(db.Boolean, default=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def sync_dispatch_columns():
    inspector = inspect(db.engine)
    if not inspector.has_table("dispatch_entries"):
        return

    existing_cols = {col["name"] for col in inspector.get_columns("dispatch_entries")}
    alter_statements = []

    if "party_name" not in existing_cols:
        alter_statements.append("ALTER TABLE dispatch_entries ADD COLUMN party_name VARCHAR(160) DEFAULT ''")
    if "received_amount" not in existing_cols:
        alter_statements.append("ALTER TABLE dispatch_entries ADD COLUMN received_amount FLOAT DEFAULT 0.0")
    if "payment_status" not in existing_cols:
        alter_statements.append("ALTER TABLE dispatch_entries ADD COLUMN payment_status VARCHAR(30) DEFAULT 'Pending'")
    if "gps" not in existing_cols:
        alter_statements.append("ALTER TABLE dispatch_entries ADD COLUMN gps VARCHAR(120) DEFAULT ''")
    if "tarpaulin_advance" not in existing_cols:
        alter_statements.append("ALTER TABLE dispatch_entries ADD COLUMN tarpaulin_advance FLOAT DEFAULT 0.0")

    for stmt in alter_statements:
        db.session.execute(text(stmt))
    if alter_statements:
        db.session.commit()


def sync_payment_voucher_columns():
    inspector = inspect(db.engine)
    if not inspector.has_table("payment_vouchers"):
        return

    existing_cols = {col["name"] for col in inspector.get_columns("payment_vouchers")}
    alter_statements = []

    if "routes_summary" not in existing_cols:
        alter_statements.append("ALTER TABLE payment_vouchers ADD COLUMN routes_summary TEXT DEFAULT ''")
    if "vehicles_summary" not in existing_cols:
        alter_statements.append("ALTER TABLE payment_vouchers ADD COLUMN vehicles_summary TEXT DEFAULT ''")
    if "is_archived" not in existing_cols:
        alter_statements.append("ALTER TABLE payment_vouchers ADD COLUMN is_archived BOOLEAN DEFAULT FALSE")
    if "updated_at" not in existing_cols:
        alter_statements.append("ALTER TABLE payment_vouchers ADD COLUMN updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
    if "created_at" not in existing_cols:
        alter_statements.append("ALTER TABLE payment_vouchers ADD COLUMN created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")

    for stmt in alter_statements:
        db.session.execute(text(stmt))
    if alter_statements:
        db.session.commit()


def sync_party_detail_columns():
    inspector = inspect(db.engine)
    if not inspector.has_table("party_details"):
        return

    existing_cols = {col["name"] for col in inspector.get_columns("party_details")}
    alter_statements = []

    if "is_archived" not in existing_cols:
        alter_statements.append("ALTER TABLE party_details ADD COLUMN is_archived BOOLEAN DEFAULT FALSE")
    if "updated_at" not in existing_cols:
        alter_statements.append("ALTER TABLE party_details ADD COLUMN updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
    if "created_at" not in existing_cols:
        alter_statements.append("ALTER TABLE party_details ADD COLUMN created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")

    for stmt in alter_statements:
        db.session.execute(text(stmt))
    if alter_statements:
        db.session.commit()


def sync_gps_starter_column():
    if not inspect(db.engine).has_table("custom_columns"):
        return
    existing = CustomColumn.query.filter(func.lower(CustomColumn.name_en) == "gps").first()
    if not existing:
        max_order = db.session.query(func.max(CustomColumn.sort_order)).scalar() or 0
        db.session.add(CustomColumn(name_en="GPS", name_hi="", col_type="text", sort_order=max_order + 1))
        db.session.commit()


def bootstrap_database():
    db.create_all()
    sync_dispatch_columns()
    sync_payment_voucher_columns()
    sync_party_detail_columns()

    if User.query.count() == 0:
        default_admin = User(
            username="prakash",
            full_name="Prakash Rai",
            role="Director",
            recovery_hint="Use ADMIN_RECOVERY_KEY to reset password",
        )
        default_admin.set_password("Mahadev@123")
        db.session.add(default_admin)
        db.session.commit()

    if CustomColumn.query.count() == 0:
        starter_cols = [
            CustomColumn(name_en="Party / Firm Name", name_hi="", col_type="text", sort_order=1),
            CustomColumn(name_en="Vehicle No.", name_hi="", col_type="text", sort_order=2),
            CustomColumn(name_en="Toll / Loading Expense", name_hi="", col_type="number", sort_order=3),
            CustomColumn(name_en="Payment Status", name_hi="", col_type="text", sort_order=4),
            CustomColumn(name_en="GPS", name_hi="", col_type="text", sort_order=5),
        ]
        db.session.add_all(starter_cols)
        db.session.commit()
    else:
        sync_gps_starter_column()


with app.app_context():
    bootstrap_database()


def to_float(val, default=0.0):
    try:
        if val is None or str(val).strip() == "":
            return default
        return float(val)
    except ValueError:
        return default


def _safe_csv_date(val):
    if not val:
        return ""
    if isinstance(val, (datetime, date)):
        return val.strftime("%d-%m-%Y")
    s = str(val).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(3)}-{m[2]}-{m[1]}"
    return s[:10] if len(s) >= 10 else s


def _format_due_month_label(entry_date_str):
    if not entry_date_str:
        return ""
    s = str(entry_date_str).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            dt = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return dt.strftime("%B %Y")
        except ValueError:
            return f"{m.group(2)}-{m.group(1)}"
    return s


def _compute_voucher_totals(routes_list):
    total_deduct = 0.0
    total_net = 0.0
    route_names = []
    vehicle_nos = []

    for grp in (routes_list or []):
        r_name = (grp.get("route") or "").strip()
        m_name = (grp.get("material") or "").strip()
        if r_name or m_name:
            route_names.append(f"{r_name or '-'} ({m_name})" if m_name else r_name)

        for row in (grp.get("rows") or []):
            veh = (row.get("veh") or "").strip()
            if veh:
                vehicle_nos.append(veh)

            cqty = to_float(row.get("cqty"))
            rqty = to_float(row.get("rqty"))
            raw_fqty = str(row.get("fqty") if row.get("fqty") is not None else "").strip()
            fqty = to_float(raw_fqty) if raw_fqty != "" else (rqty if rqty > 0 else cqty)
            rate = to_float(row.get("rate"))

            samt = to_float(row.get("samt"))
            bilty = to_float(row.get("bilty"))
            adv = to_float(row.get("adv"))
            party_adv = to_float(row.get("party_adv"))
            trans = to_float(row.get("trans"))
            fuel = to_float(row.get("fuel"))
            gps_amt = to_float(row.get("gps_amt"))
            tarpaulin = to_float(row.get("tarpaulin"))

            freight_amt = fqty * rate
            row_deduct = samt + bilty + adv + party_adv + trans + fuel + gps_amt + tarpaulin
            row_net = freight_amt - row_deduct

            total_deduct += row_deduct
            total_net += row_net

    return (
        round(total_deduct, 2),
        round(total_net, 2),
        ", ".join(dict.fromkeys(route_names)),
        ", ".join(dict.fromkeys(vehicle_nos)),
    )


def _compute_party_totals(rows_list, prev_due=0.0):
    sum_cqty = 0.0
    sum_rqty = 0.0
    sum_freight = 0.0
    sum_driver_adv = 0.0
    sum_acc_trans = 0.0
    sum_total_deduct = 0.0
    sum_balance = 0.0
    sum_row_prev_due = 0.0
    due_months = []
    vehicles = []

    for r in (rows_list or []):
        veh = (r.get("vehicle_no") or "").strip()
        if veh:
            vehicles.append(veh)

        cqty = to_float(r.get("challan_qty"))
        rqty_raw = str(r.get("receive_qty") if r.get("receive_qty") is not None else "").strip()
        rqty = to_float(rqty_raw) if rqty_raw != "" else cqty
        rate = to_float(r.get("rate"))
        famt_raw = str(r.get("freight_amt") if r.get("freight_amt") is not None else "").strip()
        famt = to_float(famt_raw) if famt_raw != "" else round(rqty * rate, 2)

        d_adv = to_float(r.get("driver_adv"))
        a_trans = to_float(r.get("account_transfer"))
        t_raw = str(r.get("total_amt") if r.get("total_amt") is not None else "").strip()
        t_amt = to_float(t_raw) if t_raw != "" else round(d_adv + a_trans, 2)

        b_raw = str(r.get("balance_amt") if r.get("balance_amt") is not None else "").strip()
        b_amt = to_float(b_raw) if b_raw != "" else round(famt - t_amt, 2)

        r_prev_due = to_float(r.get("prev_due"))
        r_due_month = (r.get("due_month") or "").strip()
        if r_due_month and r_due_month not in due_months:
            due_months.append(r_due_month)

        sum_cqty += cqty
        sum_rqty += rqty
        sum_freight += famt
        sum_driver_adv += d_adv
        sum_acc_trans += a_trans
        sum_total_deduct += t_amt
        sum_balance += b_amt
        sum_row_prev_due += r_prev_due

    effective_prev_due = round(sum_row_prev_due if sum_row_prev_due > 0 else to_float(prev_due), 2)
    cumulative_balance = round(sum_balance + effective_prev_due, 2)

    return {
        "cqty": round(sum_cqty, 3),
        "rqty": round(sum_rqty, 3),
        "freight": round(sum_freight, 2),
        "driver_adv": round(sum_driver_adv, 2),
        "account_transfer": round(sum_acc_trans, 2),
        "total_deduct": round(sum_total_deduct, 2),
        "rows_balance": round(sum_balance, 2),
        "prev_due": effective_prev_due,
        "due_month": ", ".join(due_months),
        "balance": cumulative_balance,
        "vehicles_summary": ", ".join(dict.fromkeys(vehicles)),
    }


def _build_party_due_lookup(exclude_id=None):
    due_map = {}
    all_parties = PartyDetail.query.order_by(PartyDetail.id.asc()).all()
    for p in all_parties:
        if exclude_id is not None and p.id == exclude_id:
            continue
        key = (p.party_name or "").strip().lower()
        if not key:
            continue
        bal = to_float(p.total_balance)
        due_month = _format_due_month_label(p.entry_date)
        try:
            pdata = json.loads(p.payload_json or "{}")
            if (pdata.get("due_month") or "").strip():
                due_month = (pdata.get("due_month") or "").strip()
        except Exception:
            pass
        if bal > 0:
            due_map[key] = {"prev_due": round(bal, 2), "due_month": due_month}
        else:
            due_map[key] = {"prev_due": 0.0, "due_month": ""}
    return due_map


def next_serial_number() -> int:
    max_sr = db.session.query(func.max(DispatchEntry.sr_no)).scalar()
    return (max_sr or 0) + 1


def next_challan_number() -> str:
    last_entry = DispatchEntry.query.order_by(DispatchEntry.id.desc()).first()
    if last_entry and last_entry.challan_no and last_entry.challan_no.isdigit():
        return str(int(last_entry.challan_no) + 1)
    return "1209"


def _build_full_backup_sections():
    known_tables = {
        "users",
        "dispatch_entries",
        "payment_vouchers",
        "custom_columns",
        "custom_rows",
        "party_details",
    }
    sections = []

    dispatches = DispatchEntry.query.order_by(DispatchEntry.sr_no.asc(), DispatchEntry.id.asc()).all()
    dispatch_rows = [
        [
            str(e.sr_no or ""),
            _safe_csv_date(e.dispatch_date),
            e.challan_no or "",
            e.vehicle_no or "",
            e.party_name or "",
            f"{e.from_location or '-'} -> {e.to_location or '-'}",
            e.material or "",
            f"{to_float(e.qty):.2f}",
            f"{to_float(e.rate):.2f}",
            f"{to_float(e.freight_amount):.2f}",
            f"{to_float(e.total_deduction):.2f}",
            f"{to_float(e.balance):.2f}",
            f"{to_float(e.received_amount):.2f}",
            e.payment_status or "Pending",
            e.gps or "",
            "Archived" if e.is_archived else "Active",
        ]
        for e in dispatches
    ]
    sections.append({
        "title": "1. Dispatch & Billing Records (Challan Data)",
        "headers": [
            "Sr", "Date", "Challan", "Vehicle", "Party", "Route",
            "Material", "Qty", "Rate", "Freight", "Deduct", "Balance",
            "Received", "Status", "GPS", "State"
        ],
        "rows": dispatch_rows,
    })

    vouchers = PaymentVoucher.query.order_by(PaymentVoucher.id.asc()).all()
    voucher_rows = [
        [
            str(v.id),
            _safe_csv_date(v.voucher_date),
            v.voucher_no or "-",
            v.debited_to or "MAHADEV TRANSPORT",
            v.routes_summary or "-",
            v.vehicles_summary or "-",
            f"{to_float(v.total_deduct):.2f}",
            f"{to_float(v.net_payable):.2f}",
            "Archived" if v.is_archived else "Active",
        ]
        for v in vouchers
    ]
    sections.append({
        "title": "2. Payment Vouchers Data",
        "headers": [
            "ID", "Date", "Voucher No", "Debited To", "Routes",
            "Vehicles", "Total Deduct", "Net Payable", "State"
        ],
        "rows": voucher_rows,
    })

    custom_cols = CustomColumn.query.order_by(CustomColumn.sort_order.asc(), CustomColumn.id.asc()).all()
    custom_row_objs = CustomRow.query.order_by(CustomRow.id.asc()).all()
    custom_headers = ["ID", "Date"] + [
        f"{c.name_en} ({c.name_hi})" if c.name_hi else c.name_en for c in custom_cols
    ]
    custom_data_rows = []
    for r in custom_row_objs:
        pdata = r.get_data()
        custom_data_rows.append(
            [str(r.id), _safe_csv_date(r.row_date)] + [str(pdata.get(str(c.id), "") or "") for c in custom_cols]
        )
    sections.append({
        "title": "3. Custom Register Builder Data",
        "headers": custom_headers,
        "rows": custom_data_rows,
    })

    party_objs = PartyDetail.query.order_by(PartyDetail.id.asc()).all()
    party_rows = [
        [
            str(p.id),
            _safe_csv_date(p.entry_date),
            p.party_name or "-",
            p.party_address or "-",
            p.mobile_numbers_text or "-",
            p.vehicles_summary or "-",
            f"{to_float(p.total_freight):.2f}",
            f"{to_float(p.total_deduct):.2f}",
            f"{to_float(p.total_balance):.2f}",
            "Archived" if p.is_archived else "Active",
        ]
        for p in party_objs
    ]
    sections.append({
        "title": "4. Party Details Ledger",
        "headers": [
            "ID", "Date", "Party Name", "Address", "Phone Numbers",
            "Vehicles", "Freight", "Total", "Balance", "State"
        ],
        "rows": party_rows,
    })

    inspector = inspect(db.engine)
    for tbl_name in inspector.get_table_names():
        if tbl_name in known_tables:
            continue
        col_names = [c["name"] for c in inspector.get_columns(tbl_name)]
        if not col_names:
            continue
        quoted_cols = ", ".join(f'"{c}"' for c in col_names)
        quoted_tbl = f'"{tbl_name}"'
        result = db.session.execute(text(f"SELECT {quoted_cols} FROM {quoted_tbl}")).fetchall()
        extra_rows = [["" if val is None else str(val) for val in row] for row in result]
        sections.append({
            "title": f"Additional Module Data: {tbl_name}",
            "headers": col_names,
            "rows": extra_rows,
        })

    return sections


def _render_pdf_bytes(sections):
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        return None

    buf = io.BytesIO()
    page_size = landscape(A4)
    margin_lr = 6 * mm
    margin_tb = 8 * mm

    doc = SimpleDocTemplate(
        buf,
        pagesize=page_size,
        leftMargin=margin_lr,
        rightMargin=margin_lr,
        topMargin=margin_tb,
        bottomMargin=margin_tb,
        title="MAHADEV TRANSPORT Full Backup Report",
    )
    styles = getSampleStyleSheet()
    story = []

    header_style = ParagraphStyle(
        "PdfHeaderCell",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=6.5,
        leading=8.0,
        textColor=colors.white,
        wordWrap="CJK",
        splitLongWords=True,
    )
    body_style = ParagraphStyle(
        "PdfBodyCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=6.2,
        leading=7.8,
        textColor=colors.HexColor("#0f172a"),
        wordWrap="CJK",
        splitLongWords=True,
    )

    story.append(Paragraph("<b>MAHADEV TRANSPORT - COMPLETE DATA BACKUP REPORT</b>", styles["Title"]))
    story.append(Paragraph(f"Generated On: {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}", styles["Normal"]))
    story.append(Spacer(1, 4 * mm))

    usable_width = page_size[0] - (2 * margin_lr)

    def _prepare_text(val):
        raw = "" if val is None else str(val)
        softened = re.sub(r"([,/;|-])(?=\S)", r"\1 ", raw)
        softened = re.sub(r"(\S{16})", r"\1 ", softened)
        escaped = softened.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return escaped

    def _compute_smart_col_widths(headers, rows, total_w):
        n = max(1, len(headers))
        weights = [1.0] * n

        for idx, h in enumerate(headers):
            hl = str(h).strip().lower()
            if hl in {"id", "sr"}:
                weights[idx] = 0.55
            elif hl in {"date", "challan", "voucher no", "status", "state", "qty", "rate", "gps"}:
                weights[idx] = 0.85
            elif hl in {"freight", "deduct", "balance", "received", "total deduct", "net payable", "total"}:
                weights[idx] = 0.95
            elif hl in {"routes", "route", "vehicles", "vehicle", "party", "party name", "address", "phone numbers"}:
                weights[idx] = 2.2
            else:
                weights[idx] = 1.15

        for r in rows[:100]:
            for idx in range(min(n, len(r))):
                cell_str = str(r[idx] or "")
                max_token = max([len(tok) for tok in cell_str.split()] or [0])
                if len(cell_str) > 45 or max_token > 18:
                    weights[idx] = max(weights[idx], 2.5)
                elif len(cell_str) > 22 or max_token > 12:
                    weights[idx] = max(weights[idx], 1.75)

        w_sum = sum(weights) or float(n)
        return [(w / w_sum) * total_w for w in weights]

    for sec in sections:
        story.append(Paragraph(f"<b>{sec['title']}</b>", styles["Heading2"]))
        headers = sec["headers"] or ["Info"]
        raw_rows = sec["rows"] if sec["rows"] else [["No records available" if idx == 0 else "" for idx in range(len(headers))]]

        col_widths = _compute_smart_col_widths(headers, raw_rows, usable_width)

        formatted_header_row = [Paragraph(_prepare_text(h), header_style) for h in headers]
        formatted_body_rows = [
            [Paragraph(_prepare_text(cell), body_style) for cell in r]
            for r in raw_rows
        ]
        table_data = [formatted_header_row] + formatted_body_rows

        tbl = Table(table_data, colWidths=col_widths, repeatRows=1, splitByRow=1)
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f294a")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#94a3b8")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(tbl)
        story.append(Spacer(1, 5 * mm))

    doc.build(story)
    return buf.getvalue()


# -------------------- AUTH & PASSWORD ROUTES --------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter(func.lower(User.username) == username).first()
        if user and user.check_password(password):
            login_user(user, remember=True)
            flash("Login successful.", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "danger")

    return render_template("login.html")


@app.route("/reset-password", methods=["GET", "POST"])
def reset_password():
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        recovery_key = request.form.get("recovery_key", "").strip()
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        expected_key = os.environ.get("ADMIN_RECOVERY_KEY", "MAHADEV-PRAKASH-2026")
        user = User.query.filter(func.lower(User.username) == username).first()

        if not user:
            flash("Username not found.", "danger")
        elif recovery_key != expected_key:
            flash("Invalid Admin Recovery Key.", "danger")
        elif len(new_password) < 6:
            flash("Password must be at least 6 characters.", "danger")
        elif new_password != confirm_password:
            flash("Passwords do not match.", "danger")
        else:
            user.set_password(new_password)
            db.session.commit()
            flash("Password reset successful.", "success")
            return redirect(url_for("login"))

    return render_template("reset_password.html")


@app.route("/change-password", methods=["POST"])
@login_required
def change_password():
    current_pw = request.form.get("current_password", "")
    new_pw = request.form.get("new_password", "")
    confirm_pw = request.form.get("confirm_password", "")

    if not current_user.check_password(current_pw):
        flash("Current password is incorrect.", "danger")
    elif len(new_pw) < 6:
        flash("New password must be at least 6 characters.", "danger")
    elif new_pw != confirm_pw:
        flash("New passwords do not match.", "danger")
    else:
        current_user.set_password(new_pw)
        db.session.commit()
        flash("Password updated securely.", "success")

    return redirect(url_for("dashboard"))


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Logged out safely. All records are preserved.", "info")
    return redirect(url_for("login"))


# -------------------- MAIN DASHBOARD & DISPATCH CRUD --------------------

@app.route("/")
@login_required
def dashboard():
    q = request.args.get("q", "").strip()
    date_filter = request.args.get("date", "").strip()
    status_filter = request.args.get("status", "").strip()
    show_archived = request.args.get("archived", "0") == "1"

    query = DispatchEntry.query.filter_by(is_archived=show_archived)

    if date_filter:
        query = query.filter(DispatchEntry.dispatch_date == date_filter)

    if status_filter in {"Pending", "Partial", "Settled"}:
        query = query.filter(DispatchEntry.payment_status == status_filter)

    if q:
        like_pat = f"%{q}%"
        query = query.filter(
            db.or_(
                DispatchEntry.challan_no.ilike(like_pat),
                DispatchEntry.vehicle_no.ilike(like_pat),
                DispatchEntry.driver_name.ilike(like_pat),
                DispatchEntry.party_name.ilike(like_pat),
                DispatchEntry.from_location.ilike(like_pat),
                DispatchEntry.to_location.ilike(like_pat),
                DispatchEntry.material.ilike(like_pat),
            )
        )

    entries = query.order_by(DispatchEntry.sr_no.desc()).all()

    total_received = round(sum(to_float(e.received_amount) for e in entries), 2)
    total_balance = round(sum(to_float(e.balance) for e in entries), 2)
    pending_party_amount = round(
        sum(max(to_float(e.balance) - to_float(e.received_amount), 0.0) for e in entries), 2
    )

    totals = {
        "count": len(entries),
        "freight": round(sum(to_float(e.freight_amount) for e in entries), 2),
        "advance_diesel": round(
            sum(to_float(e.driver_advance) + to_float(e.diesel) + to_float(e.party_advance) for e in entries), 2
        ),
        "bilty_ac": round(sum(to_float(e.bilty_charge) + to_float(e.ac_transfer) for e in entries), 2),
        "tarpaulin": round(sum(to_float(e.tarpaulin_advance) for e in entries), 2),
        "deduction": round(sum(to_float(e.total_deduction) for e in entries), 2),
        "balance": total_balance,
        "received": total_received,
        "pending_party": pending_party_amount,
    }

    custom_cols = CustomColumn.query.order_by(CustomColumn.sort_order.asc(), CustomColumn.id.asc()).all()
    custom_rows_raw = CustomRow.query.order_by(CustomRow.id.desc()).all()
    custom_rows = [{"id": r.id, "row_date": r.row_date, "data": r.get_data()} for r in custom_rows_raw]

    db_mode = (
        "PostgreSQL Cloud (100% Persistent)"
        if "postgresql" in app.config["SQLALCHEMY_DATABASE_URI"]
        else "Local SQLite (Set DATABASE_URL on Render)"
    )

    return render_template(
        "dashboard.html",
        entries=entries,
        totals=totals,
        next_sr=next_serial_number(),
        next_challan=next_challan_number(),
        today_str=date.today().isoformat(),
        q=q,
        date_filter=date_filter,
        status_filter=status_filter,
        show_archived=show_archived,
        custom_cols=custom_cols,
        custom_rows=custom_rows,
        db_mode=db_mode,
    )


@app.route("/dispatch/add", methods=["POST"])
@login_required
def add_dispatch():
    try:
        raw_sr = (request.form.get("sr_no") or "").strip()
        sr_val = int(float(raw_sr)) if raw_sr else next_serial_number()
        status_val = request.form.get("payment_status", "Pending").strip()
        if status_val not in {"Pending", "Partial", "Settled"}:
            status_val = "Pending"

        entry = DispatchEntry(
            sr_no=sr_val if sr_val > 0 else next_serial_number(),
            challan_no=request.form.get("challan_no", "").strip(),
            dispatch_date=request.form.get("dispatch_date", "").strip(),
            vehicle_no=request.form.get("vehicle_no", "").strip().upper(),
            driver_name=request.form.get("driver_name", "").strip(),
            driver_mobile=request.form.get("driver_mobile", "").strip(),
            owner_mobile=request.form.get("owner_mobile", "").strip(),
            party_name=request.form.get("party_name", "").strip(),
            from_location=request.form.get("from_location", "").strip(),
            to_location=request.form.get("to_location", "").strip(),
            material=request.form.get("material", "").strip(),
            qty=to_float(request.form.get("qty")),
            receive_weight=request.form.get("receive_weight", "").strip(),
            rate=to_float(request.form.get("rate")),
            driver_advance=to_float(request.form.get("driver_advance")),
            diesel=to_float(request.form.get("diesel")),
            party_advance=to_float(request.form.get("party_advance")),
            bilty_charge=to_float(request.form.get("bilty_charge")),
            ac_transfer=to_float(request.form.get("ac_transfer")),
            tarpaulin_advance=to_float(request.form.get("tarpaulin_advance")),
            received_amount=to_float(request.form.get("received_amount")),
            payment_status=status_val,
            gps=request.form.get("gps", "").strip(),
            remarks=request.form.get("remarks", "").strip(),
        )
        entry.recalculate()
        db.session.add(entry)
        db.session.commit()
        label = f"Challan #{entry.challan_no}" if entry.challan_no else f"Sr. {entry.sr_no}"
        flash(f"{label} saved successfully.", "success")
    except Exception as exc:
        db.session.rollback()
        flash(f"Error saving entry: {exc}", "danger")

    return redirect(url_for("dashboard"))


@app.route("/dispatch/<int:entry_id>/edit", methods=["GET", "POST"])
@login_required
def edit_dispatch(entry_id):
    entry = db.get_or_404(DispatchEntry, entry_id)
    if request.method == "POST":
        try:
            status_val = request.form.get("payment_status", entry.payment_status or "Pending").strip()
            if status_val not in {"Pending", "Partial", "Settled"}:
                status_val = "Pending"

            entry.challan_no = request.form.get("challan_no", "").strip()
            entry.dispatch_date = request.form.get("dispatch_date", "").strip()
            entry.vehicle_no = request.form.get("vehicle_no", "").strip().upper()
            entry.driver_name = request.form.get("driver_name", "").strip()
            entry.driver_mobile = request.form.get("driver_mobile", "").strip()
            entry.owner_mobile = request.form.get("owner_mobile", "").strip()
            entry.party_name = request.form.get("party_name", "").strip()
            entry.from_location = request.form.get("from_location", "").strip()
            entry.to_location = request.form.get("to_location", "").strip()
            entry.material = request.form.get("material", "").strip()
            entry.qty = to_float(request.form.get("qty"))
            entry.receive_weight = request.form.get("receive_weight", "").strip()
            entry.rate = to_float(request.form.get("rate"))
            entry.driver_advance = to_float(request.form.get("driver_advance"))
            entry.diesel = to_float(request.form.get("diesel"))
            entry.party_advance = to_float(request.form.get("party_advance"))
            entry.bilty_charge = to_float(request.form.get("bilty_charge"))
            entry.ac_transfer = to_float(request.form.get("ac_transfer"))
            entry.tarpaulin_advance = to_float(request.form.get("tarpaulin_advance"))
            entry.received_amount = to_float(request.form.get("received_amount"))
            entry.payment_status = status_val
            entry.gps = request.form.get("gps", "").strip()
            entry.remarks = request.form.get("remarks", "").strip()
            entry.recalculate()
            db.session.commit()
            flash("Record updated successfully.", "success")
            return redirect(url_for("dashboard"))
        except Exception as exc:
            db.session.rollback()
            flash(f"Update error: {exc}", "danger")

    return render_template("edit_dispatch.html", entry=entry)


@app.route("/dispatch/<int:entry_id>/payment", methods=["POST"])
@login_required
def update_dispatch_payment(entry_id):
    entry = db.get_or_404(DispatchEntry, entry_id)
    try:
        entry.received_amount = to_float(request.form.get("received_amount"))
        status_val = request.form.get("payment_status", "").strip()
        if status_val in {"Pending", "Partial", "Settled"}:
            entry.payment_status = status_val
        else:
            if entry.received_amount <= 0:
                entry.payment_status = "Pending"
            elif entry.balance > 0 and entry.received_amount < entry.balance:
                entry.payment_status = "Partial"
            elif entry.balance > 0 and entry.received_amount >= entry.balance:
                entry.payment_status = "Settled"
            else:
                entry.payment_status = "Pending"
        db.session.commit()
        label = f"Challan #{entry.challan_no}" if entry.challan_no else f"Sr. {entry.sr_no}"
        flash(f"Payment status ({entry.payment_status}) updated for {label}.", "success")
    except Exception as exc:
        db.session.rollback()
        flash(f"Payment update error: {exc}", "danger")
    return redirect(url_for("dashboard"))


@app.route("/dispatch/<int:entry_id>/toggle-archive", methods=["POST"])
@login_required
def toggle_archive_dispatch(entry_id):
    entry = db.get_or_404(DispatchEntry, entry_id)
    entry.is_archived = not entry.is_archived
    db.session.commit()
    msg = "Moved to archive." if entry.is_archived else "Restored to active records."
    flash(msg, "info")
    return redirect(url_for("dashboard"))


@app.route("/dispatch/<int:entry_id>/delete", methods=["POST"])
@login_required
def delete_dispatch(entry_id):
    entry = db.get_or_404(DispatchEntry, entry_id)
    label = f"Challan #{entry.challan_no}" if entry.challan_no else f"Sr. {entry.sr_no}"
    try:
        db.session.delete(entry)
        db.session.commit()
        flash(f"Record ({label}) permanently deleted.", "warning")
    except Exception as exc:
        db.session.rollback()
        flash(f"Delete error: {exc}", "danger")
    return redirect(url_for("dashboard"))


# -------------------- PRINTABLE FORMATS (REGISTER & CHALLAN) --------------------

@app.route("/print/register")
@login_required
def print_register():
    date_filter = request.args.get("date", "").strip()
    query = DispatchEntry.query.filter_by(is_archived=False)
    if date_filter:
        query = query.filter(DispatchEntry.dispatch_date == date_filter)
    entries = query.order_by(DispatchEntry.sr_no.asc()).all()

    summary = {
        "freight": round(sum(to_float(e.freight_amount) for e in entries), 2),
        "advance": round(sum(to_float(e.driver_advance) + to_float(e.party_advance) for e in entries), 2),
        "expense": round(
            sum(
                to_float(e.diesel) + to_float(e.bilty_charge) + to_float(e.ac_transfer) + to_float(e.tarpaulin_advance)
                for e in entries
            ),
            2,
        ),
        "balance": round(sum(to_float(e.balance) for e in entries), 2),
        "received": round(sum(to_float(e.received_amount) for e in entries), 2),
    }
    return render_template(
        "print_register.html",
        entries=entries,
        summary=summary,
        register_date=fmt_date_dmy(date_filter or date.today().isoformat()),
    )


@app.route("/print/challan/<int:entry_id>")
@login_required
def print_challan(entry_id):
    entry = db.get_or_404(DispatchEntry, entry_id)
    return render_template("print_challan.html", entry=entry)


# -------------------- PAYMENT VOUCHER ROUTES --------------------

@app.route("/payment-voucher-form", methods=["GET"])
@login_required
def payment_voucher_form():
    today_str = datetime.now().strftime("%Y-%m-%d")
    q = (request.args.get("q") or "").strip().lower()
    date_from = (request.args.get("date_from") or "").strip()
    date_to = (request.args.get("date_to") or "").strip()
    view_tab = (request.args.get("tab") or "active").strip().lower()

    query = PaymentVoucher.query.filter_by(is_archived=(view_tab == "archived"))
    if date_from:
        query = query.filter(PaymentVoucher.voucher_date >= date_from)
    if date_to:
        query = query.filter(PaymentVoucher.voucher_date <= date_to)

    all_vouchers = query.order_by(PaymentVoucher.id.desc()).all()
    if q:
        filtered = []
        for v in all_vouchers:
            hay = " ".join([
                v.voucher_no or "",
                v.voucher_date or "",
                fmt_date_dmy(v.voucher_date),
                v.debited_to or "",
                v.routes_summary or "",
                v.vehicles_summary or "",
                f"{v.net_payable or 0:.2f}",
            ]).lower()
            if q in hay:
                filtered.append(v)
        all_vouchers = filtered

    period_total_payable = round(sum((v.net_payable or 0.0) for v in all_vouchers), 2)
    period_total_deduct = round(sum((v.total_deduct or 0.0) for v in all_vouchers), 2)

    return render_template(
        "payment_voucher_form.html",
        today_str=today_str,
        vouchers=all_vouchers,
        q=request.args.get("q") or "",
        date_from=date_from,
        date_to=date_to,
        view_tab=view_tab,
        period_total_payable=period_total_payable,
        period_total_deduct=period_total_deduct,
    )


@app.route("/payment-voucher/save", methods=["POST"])
@login_required
def save_payment_voucher():
    try:
        data = request.get_json(silent=True) or {}
        raw_vid = data.get("voucher_id")
        voucher_id = int(raw_vid) if str(raw_vid or "").strip().isdigit() else None

        routes_list = data.get("routes") or []
        calc_deduct, calc_net, routes_sum, vehicles_sum = _compute_voucher_totals(routes_list)

        if voucher_id is not None:
            v = db.session.get(PaymentVoucher, voucher_id)
            if not v:
                return jsonify({"ok": False, "error": "Voucher not found"}), 404
        else:
            v = PaymentVoucher()
            db.session.add(v)

        data["total_deduct"] = calc_deduct
        data["net_payable"] = calc_net

        v.voucher_no = (data.get("voucher_no") or "").strip()
        v.voucher_date = (data.get("voucher_date") or "").strip()
        v.debited_to = (data.get("debited_to") or "MAHADEV TRANSPORT").strip()
        v.pan_no = (data.get("pan_no") or "").strip()
        v.top_bank = (data.get("top_bank") or "").strip()
        v.top_ac = (data.get("top_ac") or "").strip()
        v.ifsc_code = (data.get("ifsc_code") or "").strip()
        v.rupees_words = (data.get("rupees_words") or "").strip()
        v.bot_bank = (data.get("bot_bank") or "").strip()
        v.bot_ac = (data.get("bot_ac") or "").strip()
        v.cheque_no = (data.get("cheque_no") or "").strip()
        v.cheque_date = (data.get("cheque_date") or "").strip()
        v.total_deduct = calc_deduct
        v.net_payable = calc_net
        v.routes_summary = routes_sum
        v.vehicles_summary = vehicles_sum
        v.payload_json = json.dumps(data, ensure_ascii=False)

        db.session.commit()
        return jsonify({
            "ok": True,
            "voucher_id": v.id,
            "total_deduct": calc_deduct,
            "net_payable": calc_net,
        })
    except Exception as exc:
        db.session.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/payment-voucher/<int:voucher_id>/archive", methods=["POST"])
@login_required
def toggle_archive_payment_voucher(voucher_id):
    v = db.get_or_404(PaymentVoucher, voucher_id)
    v.is_archived = not bool(v.is_archived)
    db.session.commit()
    flash("Voucher archive status updated.", "success")
    return redirect(url_for("payment_voucher_form", tab="archived" if v.is_archived else "active"))


@app.route("/payment-voucher/<int:voucher_id>/delete", methods=["POST"])
@login_required
def delete_payment_voucher(voucher_id):
    v = db.get_or_404(PaymentVoucher, voucher_id)
    tab = "archived" if v.is_archived else "active"
    db.session.delete(v)
    db.session.commit()
    flash("Payment voucher permanently deleted.", "success")
    return redirect(url_for("payment_voucher_form", tab=tab))


# -------------------- PARTY DETAILS ROUTES --------------------

@app.route("/party-details", methods=["GET"])
@login_required
def party_details_form():
    today_str = datetime.now().strftime("%Y-%m-%d")
    q = (request.args.get("q") or "").strip().lower()
    date_from = (request.args.get("date_from") or "").strip()
    date_to = (request.args.get("date_to") or "").strip()
    view_tab = (request.args.get("tab") or "active").strip().lower()

    query = PartyDetail.query.filter_by(is_archived=(view_tab == "archived"))
    if date_from:
        query = query.filter(PartyDetail.entry_date >= date_from)
    if date_to:
        query = query.filter(PartyDetail.entry_date <= date_to)

    records = query.order_by(PartyDetail.id.desc()).all()
    if q:
        records = [
            p for p in records
            if q in " ".join([
                p.party_name or "",
                p.party_address or "",
                p.mobile_numbers_text or "",
                p.vehicles_summary or "",
                p.entry_date or "",
                fmt_date_dmy(p.entry_date),
            ]).lower()
        ]

    period_total_freight = round(sum((p.total_freight or 0.0) for p in records), 2)
    period_total_deduct = round(sum((p.total_deduct or 0.0) for p in records), 2)
    period_total_balance = round(sum((p.total_balance or 0.0) for p in records), 2)
    party_due_map = _build_party_due_lookup()

    resp = make_response(
        render_template(
            "party_details_form.html",
            today_str=today_str,
            party_records=records,
            q=request.args.get("q") or "",
            date_from=date_from,
            date_to=date_to,
            view_tab=view_tab,
            period_total_freight=period_total_freight,
            period_total_deduct=period_total_deduct,
            period_total_balance=period_total_balance,
            party_due_map=party_due_map,
        )
    )
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    return resp


@app.route("/party-details/save", methods=["POST"])
@login_required
def save_party_detail():
    try:
        data = request.get_json(silent=True) or {}
        raw_pid = data.get("party_id")
        party_id = int(raw_pid) if str(raw_pid or "").strip().isdigit() else None

        party_name = (data.get("party_name") or "").strip()
        due_lookup = _build_party_due_lookup(exclude_id=party_id)
        matched_due = due_lookup.get(party_name.lower(), {"prev_due": 0.0, "due_month": ""})

        account_no = (data.get("account_no") or "").strip()
        ifsc_code = (data.get("ifsc_code") or "").strip().upper()
        bank_name = (data.get("bank_name") or "").strip()

        raw_prev_due = str(data.get("prev_due") if data.get("prev_due") is not None else "").strip()
        prev_due_val = to_float(raw_prev_due) if raw_prev_due != "" else matched_due["prev_due"]

        mobiles = [str(m or "").strip() for m in (data.get("mobiles") or []) if str(m or "").strip()]
        rows_list = data.get("rows") or []
        totals = _compute_party_totals(rows_list, prev_due=prev_due_val)

        due_month_val = (
            (data.get("due_month") or "").strip()
            or totals["due_month"]
            or (matched_due["due_month"] if totals["prev_due"] > 0 else "")
        )

        if party_id is not None:
            p = db.session.get(PartyDetail, party_id)
            if not p:
                return jsonify({"ok": False, "error": "Party record not found"}), 404
        else:
            p = PartyDetail()
            db.session.add(p)

        data["party_name"] = party_name
        data["account_no"] = account_no
        data["ifsc_code"] = ifsc_code
        data["bank_name"] = bank_name
        data["prev_due"] = totals["prev_due"]
        data["due_month"] = due_month_val
        data["mobiles"] = mobiles
        data["totals"] = totals

        p.party_name = party_name
        p.party_address = (data.get("party_address") or "").strip()
        p.mobile_numbers_text = "  ".join(mobiles)
        p.entry_date = (data.get("entry_date") or "").strip()
        p.total_freight = totals["freight"]
        p.total_deduct = totals["total_deduct"]
        p.total_balance = totals["balance"]
        p.vehicles_summary = totals["vehicles_summary"]
        serialized_payload = json.dumps(data, ensure_ascii=False)
        p.payload_json = serialized_payload

        db.session.commit()
        return jsonify({
            "ok": True,
            "party_id": p.id,
            "total_freight": totals["freight"],
            "total_deduct": totals["total_deduct"],
            "total_balance": totals["balance"],
            "prev_due": totals["prev_due"],
            "due_month": due_month_val,
            "account_no": account_no,
            "ifsc_code": ifsc_code,
            "bank_name": bank_name,
            "record": {
                "id": p.id,
                "entry_date": fmt_date_dmy(p.entry_date) if p.entry_date else "-",
                "party_name": p.party_name or "-",
                "party_address": p.party_address or "-",
                "mobile_numbers_text": p.mobile_numbers_text or "-",
                "vehicles_summary": p.vehicles_summary or "-",
                "account_no": account_no or "-",
                "ifsc_code": ifsc_code or "-",
                "bank_name": bank_name or "-",
                "prev_due": totals["prev_due"],
                "due_month": due_month_val or "-",
                "total_freight": p.total_freight or 0.0,
                "total_deduct": p.total_deduct or 0.0,
                "total_balance": p.total_balance or 0.0,
                "is_archived": bool(p.is_archived),
                "payload_json": serialized_payload,
            },
        })
    except Exception as exc:
        db.session.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/party-details/<int:party_id>/archive", methods=["POST"])
@login_required
def toggle_archive_party_detail(party_id):
    p = db.get_or_404(PartyDetail, party_id)
    p.is_archived = not bool(p.is_archived)
    db.session.commit()
    flash("Party record archive status updated.", "success")
    return redirect(url_for("party_details_form", tab="archived" if p.is_archived else "active"))


@app.route("/party-details/<int:party_id>/delete", methods=["POST"])
@login_required
def delete_party_detail(party_id):
    p = db.get_or_404(PartyDetail, party_id)
    tab = "archived" if p.is_archived else "active"
    db.session.delete(p)
    db.session.commit()
    flash("Party detail record permanently deleted.", "success")
    return redirect(url_for("party_details_form", tab=tab))


# -------------------- CUSTOM REGISTER (DYNAMIC ADD / DELETE COLUMNS) --------------------

@app.route("/custom-register/columns/add", methods=["POST"])
@login_required
def add_custom_column():
    name_en = request.form.get("name_en", "").strip()
    name_hi = request.form.get("name_hi", "").strip()
    col_type = request.form.get("col_type", "text").strip()
    if name_en:
        max_order = db.session.query(func.max(CustomColumn.sort_order)).scalar() or 0
        col = CustomColumn(name_en=name_en, name_hi=name_hi, col_type=col_type, sort_order=max_order + 1)
        db.session.add(col)
        db.session.commit()
        flash(f"Column '{name_en}' added.", "success")
    return redirect(url_for("dashboard") + "#custom-register")


@app.route("/custom-register/columns/<int:col_id>/delete", methods=["POST"])
@login_required
def delete_custom_column(col_id):
    col = db.get_or_404(CustomColumn, col_id)
    db.session.delete(col)
    db.session.commit()
    flash(f"Column '{col.name_en}' removed.", "info")
    return redirect(url_for("dashboard") + "#custom-register")


@app.route("/custom-register/rows/add", methods=["POST"])
@login_required
def add_custom_row():
    cols = CustomColumn.query.order_by(CustomColumn.sort_order.asc(), CustomColumn.id.asc()).all()
    row_date = request.form.get("row_date", "").strip() or date.today().isoformat()
    payload = {}
    for c in cols:
        payload[str(c.id)] = request.form.get(f"col_{c.id}", "").strip()
    row = CustomRow(row_date=row_date, data_json=json.dumps(payload, ensure_ascii=False))
    db.session.add(row)
    db.session.commit()
    flash("Custom register row saved.", "success")
    return redirect(url_for("dashboard") + "#custom-register")


@app.route("/custom-register/rows/<int:row_id>/delete", methods=["POST"])
@login_required
def delete_custom_row(row_id):
    row = db.get_or_404(CustomRow, row_id)
    db.session.delete(row)
    db.session.commit()
    flash("Custom row deleted.", "info")
    return redirect(url_for("dashboard") + "#custom-register")


# -------------------- CSV BACKUP EXPORT --------------------

@app.route("/export/csv")
@login_required
def export_csv():
    entries = DispatchEntry.query.filter_by(is_archived=False).order_by(DispatchEntry.sr_no.asc()).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Sr No", "Challan No", "Date", "Vehicle No", "Driver Name", "Driver Mobile",
        "Party Name", "From", "To", "Material", "Qty", "Rate", "Freight (INR)",
        "Driver Advance", "Diesel", "Party Advance", "Bilty Charge", "A/c Transfer",
        "Tarpaulin Advance", "Total Deduction", "Balance (INR)", "Received Amount (INR)",
        "Payment Status", "GPS", "Remarks"
    ])
    for e in entries:
        writer.writerow([
            e.sr_no, e.challan_no, _safe_csv_date(e.dispatch_date), e.vehicle_no, e.driver_name, e.driver_mobile,
            e.party_name, e.from_location, e.to_location, e.material, e.qty, e.rate, e.freight_amount,
            e.driver_advance, e.diesel, e.party_advance, e.bilty_charge, e.ac_transfer,
            e.tarpaulin_advance, e.total_deduction, e.balance, e.received_amount,
            e.payment_status, e.gps, e.remarks
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=mahadev_transport_backup_{date.today().isoformat()}.csv"},
    )


# -------------------- COMBINED PDF / PRINT BACKUP EXPORT --------------------

@app.route("/export/full-backup-pdf")
@login_required
def export_full_backup_pdf():
    sections = _build_full_backup_sections()
    pdf_bytes = _render_pdf_bytes(sections)
    if pdf_bytes:
        filename = f"mahadev_transport_full_backup_{date.today().isoformat()}.pdf"
        return Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    return redirect(url_for("export_full_report", autoprint="1"))


@app.route("/export/full-report")
@login_required
def export_full_report():
    sections = _build_full_backup_sections()
    autoprint = request.args.get("autoprint", "0") == "1"
    return render_template(
        "full_backup_report.html",
        sections=sections,
        generated_at=datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
        autoprint=autoprint,
    )


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
