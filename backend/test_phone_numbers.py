"""Telefon biçimi testleri (DB gerekmez): yurt dışı numaralara 0/90 eklenmemeli."""
import unittest

import customer_contact as cc
import google_calendar_sync as gcs
import whatsapp_messages as wm


class DisplayPhoneTest(unittest.TestCase):
    def test_turkish_mobile(self):
        self.assertEqual(cc.display_phone('5359708001'), '05359708001')
        self.assertEqual(cc.display_phone('905359708001'), '05359708001')
        self.assertEqual(cc.display_phone('0535 970 80 01'), '0535 970 80 01')

    def test_foreign_numbers_keep_country_code(self):
        self.assertEqual(cc.display_phone('436601234567'), '+436601234567')
        # 10 haneli yurt dışı numara (Norveç / Danimarka) TR sanılmamalı.
        self.assertEqual(cc.display_phone('4740612345'), '+4740612345')
        self.assertEqual(cc.display_phone(''), '')

    def test_messages_and_calendar(self):
        staff_msg = wm.build_appointment_created_staff_message(
            '436601234567', '01.01.2027', '12:00', 60, 1000, customer_name='Test Kişi', manual=True,
        )
        self.assertIn('+436601234567', staff_msg)
        self.assertNotIn('0436601234567', staff_msg)
        cancel_msg = wm.build_staff_cancel_notification_message(
            'Test Kişi', '4740612345', '01.01.2027', '12:00', 60,
        )
        self.assertIn('+4740612345', cancel_msg)
        self.assertEqual(gcs._phone_display('4740612345'), '+4740612345')
        self.assertEqual(gcs._phone_display('5359708001'), '05359708001')
        self.assertEqual(gcs._phone_display('1234567890'), '-')


if __name__ == '__main__':
    unittest.main()
