"""
The QUAC Processing provider and its one algorithm, Write QUAC catalogue
(`quac:writequaccatalogue`), which writes a project file's catalogue as
Project ▸ Write STAC does, as the project's choice says
(`desktop.write_as_set`): linking its data, or exporting a copy of every
layer, from a project of its own. An export is then uploaded to an S3
bucket where the parameters name one, or where the project's QUAC page turns
an upload on (`upload.py`).

Each run reads its project file into a new `QgsProject`, never the one on
screen, and releases its layers before it returns, so the runs of QGIS's batch
mode share nothing. It runs on QGIS's main thread (no threading flag), where
QGIS reads a project.
"""

from __future__ import annotations

import os
from typing import Any

from qgis.core import (
    Qgis,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputFile,
    QgsProcessingOutputNumber,
    QgsProcessingParameterAuthConfig,
    QgsProcessingParameterFile,
    QgsProcessingParameterString,
    QgsProcessingProvider,
)
from qgis.PyQt.QtGui import QIcon

from .desktop import ICON, NO_FORMAT_MESSAGE, FolderMissing, NoFormatTicked, ProjectUnreadable, read_mode, saved_as_file, saved_project, write_as_set
from .publish import EXPORT, catalogue_names, message
from .upload import UploadFailed, UploadProblem, pending_upload, read_credentials, result_message, run_upload, upload_target

PROJECT = 'PROJECT'
FOLDER = 'FOLDER'
ROOT_FILE = 'ROOT_FILE'
LAYERS_WRITTEN = 'LAYERS_WRITTEN'
LAYERS_LEFT_OUT = 'LAYERS_LEFT_OUT'
LAYERS_COPIED = 'LAYERS_COPIED'
LAYERS_UNCHANGED = 'LAYERS_UNCHANGED'
UPLOAD_BUCKET = 'UPLOAD_BUCKET'
UPLOAD_FOLDER = 'UPLOAD_FOLDER'
UPLOAD_ENDPOINT = 'UPLOAD_ENDPOINT'
UPLOAD_CREDENTIALS = 'UPLOAD_CREDENTIALS'
FILES_UPLOADED = 'FILES_UPLOADED'
FILES_REMOVED = 'FILES_REMOVED'

HELP = (
    'Writes the STAC catalogue of a QGIS project, as QUAC does when you save the project. '
    'It exports a copy of every layer, or links the data where it is, as chosen on the QUAC page of Project Properties. '
    'If nothing is chosen there, it exports.\n\n'
    'Give a folder here, or leave it empty to use the folder chosen on the QUAC page of Project Properties. '
    'If none is chosen there, QUAC uses the project\'s own folder. '
    'The algorithm writes the catalogue even if the project is not set to write it on each save.\n\n'
    'The algorithm reads the project file as you last saved it, not the project open in QGIS. '
    'So you can run it over many project files in batch mode, or from the command line with qgis_process.\n\n'
    'If the project links its data, QUAC writes Parks.stac.json for a project named Parks.qgz, and a Parks.stac folder beside it with the other documents and each layer\'s style. '
    'It leaves out a layer if its data file is outside the folder, if its data is in a database, or if its web address holds a user name or password. '
    'It also leaves out a layer that QGIS could not open, except a WMS, WMTS or XYZ layer. '
    'The log lists each layer left out, and what to do to include it.\n\n'
    'If the project exports, QUAC writes only the Parks.stac folder, in Portolan\'s layout, starting from Parks.stac/catalog.json. '
    'Each layer has a folder of its own there, with its collection.json, thumbnail and style, and a copy of its data in each format ticked on the QUAC page. '
    'An export includes layers whose data is outside the folder or in a database.\n\n'
    'QUAC can then upload the export to an S3 bucket, or to an S3-compatible store at another endpoint. '
    'Give a bucket here, or leave it empty to use the upload settings on the QUAC page. '
    'If you give a bucket here, QUAC also takes the folder, endpoint and credentials from here, and ignores the ones on the QUAC page. '
    'For the credentials, choose an "AWS S3" configuration from QGIS\'s Authentication Manager.\n\n'
    'QUAC uploads only the files that changed since the last upload, and removes files that are no longer in the catalogue. '
    'If the upload fails, the export stays in its folder, and the next run uploads what was missed.'
)


def _flag(new_group: str, new_name: str, old_name: str) -> Any:
    """An enum value by its QGIS 3.36-and-later name in `Qgis`, or its earlier name on `QgsProcessingAlgorithm` or `QgsProcessingParameterFile`."""
    group = getattr(Qgis, new_group, None)
    if group is not None and hasattr(group, new_name):
        return getattr(group, new_name)
    for owner in (QgsProcessingAlgorithm, QgsProcessingParameterFile):
        if hasattr(owner, old_name):
            return getattr(owner, old_name)
    raise AttributeError(old_name)


class QuacProvider(QgsProcessingProvider):
    """The QUAC provider in the Processing Toolbox."""

    def id(self) -> str:
        return 'quac'

    def name(self) -> str:
        return 'QUAC'

    def longName(self) -> str:  # noqa: N802 - the name QGIS calls
        return 'QUAC'

    def icon(self) -> QIcon:
        return QIcon(ICON)

    def loadAlgorithms(self) -> None:  # noqa: N802 - the name QGIS calls
        self.addAlgorithm(WriteCatalogue())


class WriteCatalogue(QgsProcessingAlgorithm):
    """Write QUAC catalogue: a project file's catalogue, into its chosen folder or the one given."""

    def name(self) -> str:
        return 'writequaccatalogue'

    def displayName(self) -> str:  # noqa: N802 - the name QGIS calls
        return 'Write QUAC catalogue'

    def shortHelpString(self) -> str:  # noqa: N802 - the name QGIS calls
        return HELP

    def icon(self) -> QIcon:
        return QIcon(ICON)

    def flags(self) -> Any:
        return super().flags() | _flag('ProcessingAlgorithmFlag', 'NoThreading', 'FlagNoThreading')

    def createInstance(self) -> 'WriteCatalogue':  # noqa: N802 - the name QGIS calls
        return WriteCatalogue()

    def initAlgorithm(self, config: Any = None) -> None:  # noqa: N802 - the name QGIS calls
        self.addParameter(QgsProcessingParameterFile(
            PROJECT,
            'Project file',
            _flag('ProcessingFileParameterBehavior', 'File', 'File'),
            fileFilter='QGIS projects (*.qgz *.qgs *.QGZ *.QGS)',
        ))
        self.addParameter(QgsProcessingParameterFile(
            FOLDER,
            "Folder for the catalogue (empty: the project's chosen folder)",
            _flag('ProcessingFileParameterBehavior', 'Folder', 'Folder'),
            optional=True,
        ))
        for name, description in ((UPLOAD_BUCKET, "S3 bucket to upload an export to (empty: the QUAC page's upload settings)"), (UPLOAD_FOLDER, 'Folder in the bucket'), (UPLOAD_ENDPOINT, 'Endpoint of an S3-compatible store (empty: Amazon S3)')):
            self.addParameter(QgsProcessingParameterString(name, description, optional=True))
        self.addParameter(QgsProcessingParameterAuthConfig(UPLOAD_CREDENTIALS, 'Credentials for the bucket', optional=True))
        self.addOutput(QgsProcessingOutputFile(ROOT_FILE, 'Root file'))
        self.addOutput(QgsProcessingOutputNumber(LAYERS_WRITTEN, 'Layers written'))
        self.addOutput(QgsProcessingOutputNumber(LAYERS_LEFT_OUT, 'Layers left out'))
        self.addOutput(QgsProcessingOutputNumber(LAYERS_COPIED, 'Layers copied'))
        self.addOutput(QgsProcessingOutputNumber(LAYERS_UNCHANGED, 'Layers unchanged'))
        self.addOutput(QgsProcessingOutputNumber(FILES_UPLOADED, 'Files uploaded'))
        self.addOutput(QgsProcessingOutputNumber(FILES_REMOVED, 'Files removed from the bucket'))

    def processAlgorithm(self, parameters: Any, context: Any, feedback: Any) -> dict[str, Any]:  # noqa: N802 - the name QGIS calls
        file_name = self.parameterAsFile(parameters, PROJECT, context)
        folder = self.parameterAsFile(parameters, FOLDER, context) or None
        bucket = self.parameterAsString(parameters, UPLOAD_BUCKET, context)
        try:
            given_target = upload_target(
                bucket,
                self.parameterAsString(parameters, UPLOAD_FOLDER, context),
                self.parameterAsString(parameters, UPLOAD_ENDPOINT, context),
                self.parameterAsString(parameters, UPLOAD_CREDENTIALS, context),
            ) if bucket.strip() else None
        except UploadFailed as failed:
            raise QgsProcessingException(failed.message) from None
        if not file_name or not file_name.lower().endswith(('.qgs', '.qgz')) or not os.path.isfile(file_name):
            raise QgsProcessingException(f'{file_name or "No project file was given"} is not a QGIS project file. Choose a .qgz or .qgs file.')
        try:
            with saved_project(os.path.abspath(file_name)) as project:
                if not saved_as_file(project):
                    raise QgsProcessingException(f'{file_name} is not a QGIS project file. Choose a .qgz or .qgs file.')
                target = os.path.abspath(folder) if folder else None
                exporting = read_mode(project) == EXPORT
                if given_target is not None and not exporting:
                    raise QgsProcessingException(f'The STAC catalogue was not written: an upload to {given_target.where()} needs an export, and this project links its data. Choose Export a copy of every layer on the QUAC page of its Project Properties, or leave the bucket empty.')
                root_file_name, children_folder = catalogue_names(file_name, exported=exporting)
                written_to, publication = write_as_set(project, target, feedback)
                upload = pending_upload(project, written_to, root_file_name, children_folder, given_target) if exporting else None
        except ProjectUnreadable as unreadable:
            raise QgsProcessingException(f'The project {unreadable.file_name} could not be read: {unreadable.reason}. Open it in QGIS to check it, and run this again.') from None
        except NoFormatTicked:
            raise QgsProcessingException(NO_FORMAT_MESSAGE) from None
        except FolderMissing as missing:
            raise QgsProcessingException(f'The STAC catalogue was not written, because its folder does not exist: {missing.folder}. Choose a folder that exists, or one on the QUAC page of the project\'s Project Properties.') from None
        if publication is None:
            raise QgsProcessingException('The export of the STAC catalogue was cancelled. Nothing was changed.')
        if publication.refusal is not None:
            raise QgsProcessingException(publication.refusal)
        level, text = message(publication)
        if level == 'info':
            feedback.pushInfo(text)
        else:
            feedback.pushWarning(text)
        uploaded = removed = 0
        if isinstance(upload, UploadProblem):
            raise QgsProcessingException(upload.message)
        if upload is not None:
            try:
                result = run_upload(upload, read_credentials(upload.target), feedback.isCanceled, feedback.setProgress)
            except UploadFailed as failed:
                raise QgsProcessingException(failed.message) from None
            feedback.pushInfo(result_message(upload.target, result))
            if result.cancelled:
                raise QgsProcessingException(result_message(upload.target, result))
            uploaded, removed = len(result.uploaded), len(result.removed)
        return {
            ROOT_FILE: os.path.join(written_to, *publication.root_file_name.split('/')),
            LAYERS_WRITTEN: publication.layer_count,
            LAYERS_LEFT_OUT: len(publication.left_out),
            LAYERS_COPIED: len(publication.copied),
            LAYERS_UNCHANGED: len(publication.unchanged),
            FILES_UPLOADED: uploaded,
            FILES_REMOVED: removed,
        }
