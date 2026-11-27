'''
pickmix: tests for per-kind star file export
'''

# Import external dependencies
import csv, pytest
from pathlib import Path

# Import internal pickmix objects
from pickmix.config import Kind
from pickmix.estimate.registry import Fit
from pickmix.export import Item, export_csv, export_kind, recommend_box
from pickmix.geometry import match_items
from pickmix.model import Pick
from pickmix.utils.io import Tomogram
from pickmix.utils.star import read_star_loop

# TOMO: 32 x 24 x 16 unbinned voxels at 1.34 A, reconstructed at 5.36 A
TOMO: Tomogram = Tomogram('T', 'T', Path('r.mrc'), None, 5.36, (4, 6, 8), 1.34, (32, 24, 16))

# KIND: a passthrough kind with a 100 A box
KIND: Kind = Kind(marker_a=100, box_a=100)

# _item: a pick of kind yellow with its fit at the same place
def _item(i: int, x: float, y: float, z: float, snr: float, flag: str = '', box: float = 100.0) -> Item:
    return (
        Pick(i, 'T', 'yellow', x, y, z),
        Fit(x=x, y=y, z=z, radius_a=50.0, box_a=box, snr=snr, z_lo=round(z), z_hi=round(z), flag=flag),
    )

# TestExport: star files, filters and the box recommendation
class TestExport:
    # test_files: particles.star and a per-tomogram file with centred Angstrom coordinates
    def test_files(self, tmp_path: Path) -> None:
        s = export_kind('yellow', KIND, [_item(1, 4, 3, 2, 1.5), _item(2, 0, 0, 0, 2.0)], {'T': TOMO}, tmp_path)
        rows = read_star_loop(tmp_path / 'relion' / 'yellow' / 'particles.star')
        assert [r['rlnTomoName'] for r in rows] == ['T', 'T']
        assert (rows[0]['rlnCenteredCoordinateXAngst'], rows[0]['rlnCenteredCoordinateYAngst'], rows[0]['rlnCenteredCoordinateZAngst']) == ('0.00', '0.00', '0.00')
        assert rows[1]['rlnCenteredCoordinateXAngst'] == '-21.44' and rows[1]['rlnAutopickFigureOfMerit'] == '2.000'
        assert len(read_star_loop(tmp_path / 'relion' / 'yellow' / 'T_coords.star')) == 2
        assert s.written == 2 and s.box_a == 100 and s.box_px == 10

    # test_filters: minimum SNR and flagged picks are dropped and counted
    def test_filters(self, tmp_path: Path) -> None:
        items = [_item(1, 1, 1, 1, 0.5), _item(2, 2, 2, 2, 3.0, flag='edge'), _item(3, 3, 3, 3, 3.0)]
        s = export_kind('yellow', KIND, items, {'T': TOMO}, tmp_path, min_snr=1.0, drop_flagged=True)
        assert (s.written, s.below_snr, s.dropped_flagged) == (1, 1, 1)

    # test_nothing_left: an empty result is an error, not an empty file
    def test_nothing_left(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match='no particles'):
            export_kind('yellow', KIND, [_item(1, 1, 1, 1, 0.5)], {'T': TOMO}, tmp_path, min_snr=2.0)

    # test_old_files_removed: a tomogram that no longer has particles loses its file
    def test_old_files_removed(self, tmp_path: Path) -> None:
        other = Tomogram('U', 'U', Path('u.mrc'), None, 5.36, (4, 6, 8), 1.34, (32, 24, 16))
        first = [_item(1, 1, 1, 1, 1.0), (Pick(2, 'U', 'yellow', 1, 1, 1), _item(2, 1, 1, 1, 1.0)[1])]
        export_kind('yellow', KIND, first, {'T': TOMO, 'U': other}, tmp_path)
        assert (tmp_path / 'relion' / 'yellow' / 'U_coords.star').exists()
        export_kind('yellow', KIND, first[:1], {'T': TOMO, 'U': other}, tmp_path)
        assert not (tmp_path / 'relion' / 'yellow' / 'U_coords.star').exists()

    # test_import_index: one absolute row per tomogram, rewritten on each export
    def test_import_index(self, tmp_path: Path) -> None:
        other = Tomogram('U', 'U', Path('u.mrc'), None, 5.36, (4, 6, 8), 1.34, (32, 24, 16))
        items = [_item(1, 1, 1, 1, 1.0), (Pick(2, 'U', 'yellow', 1, 1, 1), _item(2, 1, 1, 1, 1.0)[1])]
        s = export_kind('yellow', KIND, items, {'T': TOMO, 'U': other}, tmp_path)
        rows = read_star_loop(s.index)
        assert [r['rlnTomoName'] for r in rows] == ['T', 'U']
        assert all(Path(r['rlnTomoImportParticleFile']).is_absolute() and Path(r['rlnTomoImportParticleFile']).exists() for r in rows)
        s = export_kind('yellow', KIND, items[:1], {'T': TOMO, 'U': other}, tmp_path)
        assert [r['rlnTomoName'] for r in read_star_loop(s.index)] == ['T']

    # test_recommend_box: a fixed box wins; otherwise a percentile of the fits, in even pixels
    def test_recommend_box(self) -> None:
        assert recommend_box(KIND, []) == (100, 10)
        ring = Kind(marker_a=600, estimator='ring')
        items = [_item(i, 1, 1, 1, 1.0, box=b) for i, b in enumerate((1000.0, 1100.0, 1200.0))]
        assert recommend_box(ring, items, percentile=100.0) == (1200.0, 114)
        assert recommend_box(ring, []) == (0.0, 0)

    # test_parent_columns: a kind with a parent writes subtomogram angles, zero refined angles and the tilt prior, and leaves out unmatched picks
    def test_parent_columns(self, tmp_path: Path) -> None:
        cage = _item(1, 4, 3, 2, 1.0)
        near, far = _item(2, 4 + 56, 3, 2, 0.0), _item(3, 4, 3, 22, 0.0)
        kind = Kind(marker_a=40, box_a=200, parent='cage', tilt_prior_deg=0.0)
        radius = 56 * 5.36
        cage = (cage[0], cage[1].model_copy(update={'radius_a': radius}))
        parents = match_items([near, far], [cage], kind.parent_tolerance_a, {'T': TOMO})
        s = export_kind('green', kind, [near, far], {'T': TOMO}, tmp_path, parents=parents)
        assert (s.written, s.unmatched) == (1, 1)
        [row] = read_star_loop(tmp_path / 'relion' / 'green' / 'particles.star')
        assert (row['rlnTomoSubtomogramRot'], row['rlnTomoSubtomogramTilt'], row['rlnTomoSubtomogramPsi']) == ('0.0000', '90.0000', '0.0000')
        assert (row['rlnAngleRot'], row['rlnAngleTilt'], row['rlnAnglePsi']) == ('0.0000', '0.0000', '0.0000')
        assert row['rlnAngleTiltPrior'] == '0.0000'

    # test_no_geometry_columns_without_parent: a plain kind writes neither angles nor a prior
    def test_no_geometry_columns_without_parent(self, tmp_path: Path) -> None:
        export_kind('yellow', KIND, [_item(1, 4, 3, 2, 1.0)], {'T': TOMO}, tmp_path)
        [row] = read_star_loop(tmp_path / 'relion' / 'yellow' / 'particles.star')
        assert not any(c.startswith(('rlnTomoSubtomogram', 'rlnAngle')) for c in row)

    # test_filament_psi_prior: a filament kind writes each fit's direction as rlnAnglePsiPrior, and a fit with none as zero
    def test_filament_psi_prior(self, tmp_path: Path) -> None:
        kind = Kind(marker_a=100, estimator='filament')
        items = [
            (Pick(1, 'T', 'rod', 4, 3, 2), Fit(x=4, y=3, z=2, radius_a=50.0, box_a=200.0, snr=5.0, z_lo=1, z_hi=3, psi_deg=37.25)),
            (Pick(2, 'T', 'rod', 1, 1, 1), Fit(x=1, y=1, z=1, radius_a=50.0, box_a=200.0, snr=0.0, z_lo=1, z_hi=1, flag='error')),
        ]
        export_kind('rod', kind, items, {'T': TOMO}, tmp_path)
        rows = read_star_loop(tmp_path / 'relion' / 'rod' / 'particles.star')
        assert [r['rlnAnglePsiPrior'] for r in rows] == ['37.2500', '0.0000']

    # test_no_psi_prior_for_other_kinds: kinds that are not filaments get no psi prior column
    def test_no_psi_prior_for_other_kinds(self, tmp_path: Path) -> None:
        export_kind('yellow', KIND, [_item(1, 4, 3, 2, 1.5)], {'T': TOMO}, tmp_path)
        assert 'rlnAnglePsiPrior' not in read_star_loop(tmp_path / 'relion' / 'yellow' / 'particles.star')[0]

    # test_all_unmatched: a kind whose picks all lack a parent is an error
    def test_all_unmatched(self, tmp_path: Path) -> None:
        kind = Kind(marker_a=40, box_a=200, parent='cage')
        with pytest.raises(ValueError, match='parent matching'):
            export_kind('green', kind, [_item(1, 4, 3, 2, 0.0)], {'T': TOMO}, tmp_path, parents={})

    # test_csv: one row per kept pick with pick and fit centres, SNR and flags
    def test_csv(self, tmp_path: Path) -> None:
        s = export_csv('yellow', [_item(1, 4, 3, 2, 1.5), _item(2, 1, 1, 1, 2.0, flag='noparent')], tmp_path)
        rows = list(csv.DictReader(open(tmp_path / 'csv' / 'yellow.csv')))
        assert s.written == 2 and s.path == tmp_path / 'csv' / 'yellow.csv'
        assert [r['snr'] for r in rows] == ['1.500', '2.000'] and rows[1]['flag'] == 'noparent'
        assert rows[0]['pick_x'] == '4.00' and rows[0]['fit_z'] == '2.00' and rows[0]['tomogram'] == 'T'

    # test_csv_filters: the SNR minimum and include_flagged drop rows, and a kind left empty is an error
    def test_csv_filters(self, tmp_path: Path) -> None:
        items = [_item(1, 4, 3, 2, 0.5), _item(2, 1, 1, 1, 2.0, flag='noparent'), _item(3, 2, 2, 2, 3.0)]
        s = export_csv('yellow', items, tmp_path, min_snr=1.0, include_flagged=False)
        assert (s.written, s.below_snr, s.excluded_flagged) == (1, 1, 1)
        with pytest.raises(ValueError, match='no picks left'):
            export_csv('yellow', items, tmp_path, min_snr=100.0)
