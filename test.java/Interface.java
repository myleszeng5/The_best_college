import javax.swing.*;
import java.awt.*;
import java.awt.event.ActionEvent;
import java.awt.event.ActionListener;

public class Interface {
    public static void main(String[] args) {
        // 1. Créer la fenêtre principale
        JFrame fenetre = new JFrame("Mon Interface Java");
        fenetre.setSize(350, 200);
        fenetre.setDefaultCloseOperation(JFrame.EXIT_ON_CLOSE);
        fenetre.setLocationRelativeTo(null); // Centrer la fenêtre
        fenetre.setLayout(new FlowLayout()); // Disposition des éléments

        // 2. Créer les éléments (Texte et Bouton)
        JLabel texte = new JLabel("Salut MZ, Java marche !");
        texte.setFont(new Font("Arial", Font.BOLD, 16));
        
        JButton bouton = new JButton("Clique-moi");

        // 3. Ajouter une action au bouton
        bouton.addActionListener(new ActionListener() {
            @Override
            public void actionPerformed(ActionEvent e) {
                texte.setText("Tu as cliqué ! Ça marche.");
            }
        });

        // 4. Ajouter les éléments à la fenêtre
        fenetre.add(texte);
        fenetre.add(bouton);

        // 5. Afficher la fenêtre
        fenetre.setVisible(true);
    }
}