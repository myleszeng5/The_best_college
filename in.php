<?php
if ($_SERVER["REQUEST_METHOD"] == "POST") {
    $nom = htmlspecialchars($_POST['nom']);
    echo "Salut " . $nom . ", PHP marche !";
} else {
    echo "Salut MZ, PHP marche !";
}
?>