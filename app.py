<!DOCTYPE html>
<html lang="hi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Full Backup Report — MAHADEV TRANSPORT</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: "Segoe UI", "Noto Sans Devanagari", Arial, sans-serif;
      background: #f1f5f9;
      color: #0f172a;
      padding: 16px;
    }
    .top-bar {
      max-width: 1360px;
      margin: 0 auto 14px;
      background: #fff;
      border: 1px solid #cbd5e1;
      border-radius: 10px;
      padding: 10px 14px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
    }
    .btn {
      border: none;
      padding: 8px 14px;
      border-radius: 7px;
      font-weight: 700;
      cursor: pointer;
      text-decoration: none;
      font-size: 0.85rem;
      display: inline-block;
    }
    .btn-navy { background: #0f294a; color: #fff; }
    .btn-green { background: #15803d; color: #fff; }
    .btn-outline { background: #fff; color: #0f294a; border: 1px solid #0f294a; }

    .report-wrap {
      max-width: 1360px;
      margin: 0 auto;
      background: #fff;
      border: 2px solid #0f294a;
      border-radius: 10px;
      padding: 18px;
    }
    .report-title {
      font-size: 1.45rem;
      font-weight: 900;
      color: #0f294a;
    }
    .report-meta {
      font-size: 0.82rem;
      color: #475569;
      margin-top: 4px;
      margin-bottom: 18px;
    }
    .section-block {
      margin-bottom: 22px;
    }
    .section-heading {
      background: #eff6ff;
      border-left: 4px solid #0f294a;
      color: #0f294a;
      font-size: 1rem;
      font-weight: 800;
      padding: 8px 12px;
      margin-bottom: 8px;
    }
    .table-wrap { overflow-x: auto; }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.76rem;
    }
    th {
      background: #0f294a;
      color: #fff;
      font-weight: 800;
      padding: 7px 8px;
      border: 1px solid #1e3a5f;
      text-align: left;
      white-space: nowrap;
    }
    td {
      padding: 6px 8px;
      border: 1px solid #cbd5e1;
      color: #0f172a;
    }
    tr:nth-child(even) td { background: #f8fafc; }

    @page {
      size: A4 landscape;
      margin: 8mm;
    }
    @media print {
      .top-bar { display: none !important; }
      body { background: #fff; padding: 0; }
      .report-wrap { border: none; padding: 0; }
    }
  </style>
</head>
<body>
  <div class="top-bar">
    <div style="display: flex; gap: 8px; flex-wrap: wrap;">
      <a href="{{ url_for('dashboard') }}" class="btn btn-outline">← Dashboard</a>
      <a href="{{ url_for('export_full_backup_pdf') }}" class="btn btn-green">⬇️ Download PDF</a>
      <button type="button" onclick="window.print()" class="btn btn-navy">🖨️ Print / Save PDF</button>
    </div>
    <div style="font-size: 0.82rem; font-weight: 700; color: #334155;">
      Generated: {{ generated_at }}
    </div>
  </div>

  <div class="report-wrap">
    <div class="report-title">MAHADEV TRANSPORT — COMPLETE DATA BACKUP</div>
    <div class="report-meta">All modules &amp; tables in one combined report · Generated on {{ generated_at }}</div>

    {% for sec in sections %}
    <div class="section-block">
      <div class="section-heading">{{ sec.title }} ({{ sec.rows|length }} records)</div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              {% for h in sec.headers %}
              <th>{{ h }}</th>
              {% endfor %}
            </tr>
          </thead>
          <tbody>
            {% for row in sec.rows %}
            <tr>
              {% for cell in row %}
              <td>{{ cell }}</td>
              {% endfor %}
            </tr>
            {% else %}
            <tr>
              <td colspan="{{ sec.headers|length }}" style="text-align:center; color:#64748b; padding:12px;">
                No records found in this section.
              </td>
            </tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
    </div>
    {% endfor %}
  </div>

  {% if autoprint %}
  <script>
    window.addEventListener("load", () => {
      setTimeout(() => window.print(), 200);
    });
  </script>
  {% endif %}
</body>
</html>
