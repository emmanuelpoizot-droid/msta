# coding=utf-8
"""Tests QGIS plugin init."""

__author__ = 'Tim Sutton <tim@linfiniti.com>'
__revision__ = '$Format:%H$'
__date__ = '17/10/2010'
__license__ = "GPL"
__copyright__ = 'Copyright 2012, Australia Indonesia Facility for '
__copyright__ += 'Disaster Reduction'

import os
import unittest
import logging
import configparser

LOGGER = logging.getLogger('QGIS')


class TestInit(unittest.TestCase):
    """Test that the plugin init is usable for QGIS.

    Based heavily on the validator class by Alessandro
    Passoti available here:

    http://github.com/qgis/qgis-django/blob/master/qgis-app/
             plugins/validator.py

    """

    def test_read_init(self):
        """Test that the plugin __init__ will validate on plugins.qgis.org."""

        # You should update this list according to the latest in
        # https://github.com/qgis/qgis-django/blob/master/qgis-app/
        #        plugins/validator.py

        required_metadata = [
            'name',
            'description',
            'version',
            'qgisMinimumVersion',
            'email',
            'author']

        file_path = os.path.abspath(os.path.join(
            os.path.dirname(__file__), os.pardir,
            'metadata.txt'))
        LOGGER.info(file_path)
        metadata = []
        parser = configparser.ConfigParser()
        parser.optionxform = str
        parser.read(file_path)
        message = 'Cannot find a section named "general" in %s' % file_path
        assert parser.has_section('general'), message
        metadata.extend(parser.items('general'))

        for expectation in required_metadata:
            message = ('Cannot find metadata "%s" in metadata source (%s).' % (
                expectation, file_path))

            self.assertIn(expectation, dict(metadata), message)

    def test_compatible_with_this_qgis(self):
        """The plugin manager of the running QGIS (3 or 4) accepts the plugin (min/max versions)."""
        from qgis.core import Qgis
        parser = configparser.ConfigParser()
        parser.optionxform = str
        parser.read(os.path.join(os.path.dirname(__file__), os.pardir, 'metadata.txt'))
        general = dict(parser.items('general'))
        minimum = general['qgisMinimumVersion']
        maximum = general.get('qgisMaximumVersion', minimum.split('.')[0] + '.99')
        current = Qgis.QGIS_VERSION.split('-')[0]
        def majorMinor(v):
            return tuple(int(x) for x in v.split('.')[:2])
        self.assertTrue(majorMinor(minimum) <= majorMinor(current) <= majorMinor(maximum),
                        f'QGIS {current} outside {minimum} - {maximum}')

if __name__ == '__main__':
    unittest.main()
