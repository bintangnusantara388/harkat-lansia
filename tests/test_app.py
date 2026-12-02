import os
import tempfile
import unittest


class HarkatLansiaTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_harkat.db")
        os.environ["DB_PATH"] = self.db_path

        import app as app_module

        app_module.DB = self.db_path
        app_module.init_db()
        app_module.app.config["TESTING"] = True
        self.app_module = app_module
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_health_and_dashboard(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {"status": "ok", "app": "HARKAT LANSIA"})

        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn(b"Muat Data Contoh (Demo)", home.data)

    def test_elder_crud_and_validation(self):
        # Empty name should fail validation
        res = self.client.post("/elders/add", data={"name": "   "}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn("Nama lansia wajib diisi".encode(), res.data)

        # Invalid age should fail validation
        res = self.client.post(
            "/elders/add", data={"name": "Ibu Ani", "age": "200"}, follow_redirects=True
        )
        self.assertIn("Usia harus berada di antara 0 hingga 130".encode(), res.data)

        # Valid create
        res = self.client.post(
            "/elders/add",
            data={
                "name": "Ibu Siti",
                "age": "76",
                "phone": "08120001",
                "address": "RW 03",
                "category": "Kondisi Krisis",
                "needs": "Pemantauan obat",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Ibu Siti", res.data)

        # Filter & search
        res = self.client.get("/elders?q=Siti&category=Kondisi+Krisis")
        self.assertIn(b"Ibu Siti", res.data)
        res = self.client.get("/elders?category=Mandiri")
        self.assertNotIn(b"Ibu Siti", res.data)

        # Detail & Edit
        res = self.client.get("/elders/1")
        self.assertEqual(res.status_code, 200)
        res = self.client.post(
            "/elders/1/edit",
            data={
                "name": "Ibu Siti Aminah",
                "age": "77",
                "phone": "08120001",
                "address": "RW 03 Melati",
                "category": "Rentan/Dependen",
                "needs": "Fisioterapi",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Ibu Siti Aminah", res.data)

        # Delete unlinks services cleanly
        self.client.post(
            "/services",
            data={"elder_id": "1", "kind": "Home care", "detail": "Kunjungan"},
        )
        res = self.client.post("/elders/1/delete", follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertNotIn(b"Ibu Siti Aminah", res.data)

        svc_page = self.client.get("/services")
        self.assertIn(b"Home care", svc_page.data)

    def test_services_and_helpers_crud(self):
        # Add helper
        res = self.client.post(
            "/helpers",
            data={"name": "Rina", "role": "Kader", "phone": "0811", "area": "RW 01"},
            follow_redirects=True,
        )
        self.assertIn(b"Rina", res.data)

        # Edit helper
        res = self.client.post(
            "/helpers/1/edit",
            data={"name": "Rina Kusuma", "role": "Relawan", "phone": "0811", "area": "RW 02"},
            follow_redirects=True,
        )
        self.assertIn(b"Rina Kusuma", res.data)

        # Add service
        res = self.client.post(
            "/services",
            data={
                "elder_id": "",
                "kind": "Transportasi",
                "detail": "Ke Puskesmas",
                "assigned": "Rina Kusuma",
                "date": "2026-12-01",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Transportasi", res.data)

        # Status update and selected option persistence
        res = self.client.post("/services/1", data={"status": "Diproses"}, follow_redirects=True)
        self.assertIn(b'<option value="Diproses" selected>', res.data)

        # Invalid status rejected
        res = self.client.post("/services/1", data={"status": "Invalid"}, follow_redirects=True)
        self.assertIn("Status layanan tidak valid".encode(), res.data)

        # Edit service
        res = self.client.post(
            "/services/1/edit",
            data={
                "elder_id": "",
                "kind": "Home care",
                "detail": "Diperbarui",
                "assigned": "Rina Kusuma",
                "date": "2026-12-02",
                "status": "Selesai",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Diperbarui", res.data)

        # Delete service & helper
        self.client.post("/services/1/delete", follow_redirects=True)
        self.client.post("/helpers/1/delete", follow_redirects=True)
        self.assertNotIn(b"Diperbarui", self.client.get("/services").data)
        helpers_after = self.client.get("/helpers").data
        self.assertIn(b"Jaringan Pendamping (0)", helpers_after)
        self.assertNotIn(b"<td><strong>Rina Kusuma</strong></td>", helpers_after)

    def test_seed_demo_once(self):
        res = self.client.post("/demo/seed", follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Ibu Siti Aminah", res.data)

        # Second seed should not duplicate
        res2 = self.client.post("/demo/seed", follow_redirects=True)
        self.assertIn("Database sudah berisi data".encode(), res2.data)

    def test_vercel_default_db_path_and_auto_init(self):
        old_db_path = os.environ.pop("DB_PATH", None)
        old_vercel = os.environ.get("VERCEL")
        try:
            os.environ["VERCEL"] = "1"
            self.assertEqual(
                self.app_module._default_db_path(),
                os.path.join(tempfile.gettempdir(), "harkat.db"),
            )
        finally:
            if old_db_path is not None:
                os.environ["DB_PATH"] = old_db_path
            if old_vercel is None:
                os.environ.pop("VERCEL", None)
            else:
                os.environ["VERCEL"] = old_vercel

        # If DB file is removed (like ephemeral /tmp reset), next request recreates tables
        os.remove(self.db_path)
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(os.path.exists(self.db_path))


if __name__ == "__main__":
    unittest.main()
