import unittest
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw
from measurement import calibrate, detect_red, candidate_from_pixels, build_export
from adm_app import create_sample, ADMApp
import tkinter as tk


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        self.original = [[650,180],[650,980]]
        self.calibration = [[230,180],[230,980]]
        self.image = Image.new('RGB',(1400,1100),'white')
        ImageDraw.Draw(self.image).line((710,180,710,980),fill='red',width=7)

    def test_known_move_and_reversed_reference(self):
        for original in [self.original,self.original[::-1]]:
            result=detect_red(self.image,original)
            self.assertEqual(len(result),1)
            self.assertAlmostEqual(abs(result[0]['offset_px'])*calibrate(self.calibration,4000),300,places=4)

    def test_thick_stroke_measures_middle(self):
        ImageDraw.Draw(self.image).line((710,180,710,980),fill='red',width=21)
        self.assertAlmostEqual(abs(detect_red(self.image,self.original)[0]['offset_px']),60)

    def test_ambiguity_is_preserved(self):
        ImageDraw.Draw(self.image).line((770,180,770,980),fill='red',width=7)
        self.assertEqual(len(detect_red(self.image,self.original)),2)

    def test_bad_scale_and_nonparallel(self):
        for value in ['bad',0,-20,'nan','inf']:
            with self.assertRaises(ValueError):calibrate(self.calibration,value)
        with self.assertRaises(ValueError):calibrate([[1,1],[1,1]],4000)
        with self.assertRaises(ValueError):candidate_from_pixels([[500,200],[900,200]],self.original)

    def test_missing_red_and_short_specks(self):
        blank=Image.new('RGB',(1400,1100),'white')
        ImageDraw.Draw(blank).ellipse((700,500,710,510),fill='red')
        self.assertEqual(detect_red(blank,self.original),[])

    def test_export_provenance_and_units(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'sample.png';self.image.save(path)
            data=build_export(path,self.image,self.calibration,4000,self.original,detect_red(self.image,self.original)[0])
            self.assertEqual(data['movement_mm'],300)
            self.assertFalse(data['model_applied'])
            self.assertTrue(data['direction_confirmation_required_in_revit'])
            self.assertEqual(len(data['source_image_sha256']),64)

    def test_resize_coordinates_and_approval_invalidation(self):
        root=tk.Tk();root.withdraw()
        try:
            app=ADMApp(root);root.update()
            app.calibration=self.calibration
            app.original=self.original
            app.scale=5
            app.detect()
            self.assertAlmostEqual(abs(app.selected['offset_px'])*app.scale,300)
            for scale in [0.35,0.8,1.25]:
                app.view_scale=scale;app.origin=(20,50)
                point=app.image_point(*app.screen_point([710,180]))
                self.assertAlmostEqual(point[0],710)
                self.assertAlmostEqual(point[1],180)
            app.known.set('2000')
            self.assertIsNone(app.selected)
            self.assertEqual(str(app.export_button['state']),'disabled')
            app.detect()
            self.assertAlmostEqual(abs(app.selected['offset_px'])*app.scale,150)
            app.begin('original')
            self.assertIsNone(app.selected)
            self.assertEqual(str(app.export_button['state']),'disabled')
        finally:
            root.destroy()


if __name__=='__main__':
    unittest.main(verbosity=2)

