// Google Apps Script: terima PDF dari bot engineer dan simpan ke folder Drive.
// Pasang: script.google.com -> proyek baru -> tempel ini -> isi TOKEN (sama dengan DRIVE_TOKEN di .env server)
// -> Deploy -> New deployment -> Web app, Execute as: Me, Who has access: Anyone -> salin URL ke DRIVE_URL.
// Skrip hanya MENAMBAH file; tidak membaca atau menghapus file lain.
const FOLDER_ID = '1VDIMZmuO2dohTRr7GF5BH3H9RWfza0tQ';   // PROSPER-SIP-ADMO SITE
const SUBFOLDER = 'Daily Report ADARO';
const TOKEN = 'ISI_TOKEN';

function subfolder_(induk, nama) {
  const ada = induk.getFoldersByName(nama);
  return ada.hasNext() ? ada.next() : induk.createFolder(nama);
}

function balas_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function doPost(e) {
  try {
    const d = JSON.parse(e.postData.contents);
    if (d.token !== TOKEN) return balas_({ok: false, error: 'token salah'});
    const nama = String(d.nama || 'laporan.pdf').replace(/[\\/]/g, '-');
    const bulan = /^\d{4}-\d{2}$/.test(d.bulan || '') ? d.bulan : Utilities.formatDate(new Date(), 'Asia/Jakarta', 'yyyy-MM');
    const folder = subfolder_(subfolder_(DriveApp.getFolderById(FOLDER_ID), SUBFOLDER), bulan);
    const blob = Utilities.newBlob(Utilities.base64Decode(d.data), d.mime || 'application/pdf', nama);
    const f = folder.createFile(blob);
    return balas_({ok: true, url: f.getUrl(), id: f.getId()});
  } catch (err) {
    return balas_({ok: false, error: String(err)});
  }
}

function doGet() {
  return balas_({ok: true, info: 'bot engineer drive aktif'});
}
