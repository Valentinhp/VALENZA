import pytest
from PySide6.QtWidgets import QLabel
from test_product_refunds import repository
from valenza.gui.app import MainWindow,create_application


@pytest.mark.parametrize('width',[680,1366])
def test_family_list_handles_long_names_and_many_people(repository,width,tmp_path):
    for index in range(8):
        repository.add_person('person-'+str(index),'Persona con nombre y apellidos completos bastante largos '+str(index))
    app=create_application([]);changes=repository.database.connection.total_changes
    window=MainWindow(database=repository.database,test_mode=True)
    window.resize(width,768);window.show()
    for _ in range(5):app.processEvents()
    view=window.dashboard_people_rows
    assert len(view.rows)==10
    assert sum(not row.isHidden() for row in view.rows)==5
    assert not view.more_button.isHidden()
    assert window.dashboard_scroll.widget().width()<=window.dashboard_scroll.viewport().width()
    view.more_button.click();app.processEvents()
    assert all(not row.isHidden() for row in view.rows)
    for index,row in enumerate(view.rows):
        label=row.findChild(QLabel,'familyPersonName')
        assert label.text()==window.dashboard_people.item(index,0).text()
        assert label.wordWrap()
        assert label.height()>=label.heightForWidth(label.width())
        assert row.findChild(QLabel,'familyMonthAmount').text()==window.dashboard_people.item(index,1).text()
    view.select(7);app.processEvents()
    identity=window.dashboard_people.item(7,5).text()
    assert window.dashboard_person_details.sections[identity].toggle.isChecked()
    view.more_button.click();app.processEvents()
    assert sum(not row.isHidden() for row in view.rows)==5
    assert repository.database.connection.total_changes==changes
    window.dashboard_scroll.verticalScrollBar().setValue(0)
    window.grab().save(str(tmp_path/'familia-compacta.png'))
    window.database=None;window.close();app.processEvents()
